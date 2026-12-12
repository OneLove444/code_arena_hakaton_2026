"""Type- and schema-driven generation using the team's TestCase contract."""
import inspect
import random
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, get_args, get_origin, get_type_hints

from ..common.models import TestCase
from ..core.schemas import Integer
from ..core.task import Task
from .strategies import PATTERNS, _case, _validate_size


def _supported(annotation: Any) -> bool:
    if annotation in (int, float, str, bool):
        return True
    if annotation is list:
        return True
    return get_origin(annotation) is list and len(get_args(annotation)) == 1 and _supported(get_args(annotation)[0])


def _item_type(annotation: Any) -> Any:
    return get_args(annotation)[0] if get_args(annotation) else int


def _random_value(annotation: Any, rng: random.Random, size: int, pattern: str) -> Any:
    if annotation is int:
        return rng.randint(-1000, 1000)
    if annotation is float:
        return rng.uniform(-1000, 1000)
    if annotation is bool:
        return bool(rng.getrandbits(1))
    if annotation is str:
        alphabet = "abcxyz012 "
        if pattern == "constant":
            return rng.choice(alphabet) * size
        return "".join(rng.choices(alphabet, k=size))
    if annotation is list or get_origin(annotation) is list:
        item = _item_type(annotation)
        # Cap nested dimensions, so a size of 10_000 doesn't create 100M values.
        inner_size = min(size, 8)
        if pattern == "constant":
            value = _random_value(item, rng, inner_size, "random")
            return [deepcopy(value) for _ in range(size)]
        if pattern == "duplicates":
            pool = [_random_value(item, rng, inner_size, "random") for _ in range(min(3, max(1, size - 1)))]
            return [deepcopy(rng.choice(pool)) for _ in range(size)]
        result = [_random_value(item, rng, inner_size, "random") for _ in range(size)]
        if item in (int, float, str, bool):
            if pattern in ("sorted", "nearly_sorted", "reversed"):
                result.sort(reverse=pattern == "reversed")
            if pattern == "nearly_sorted" and size > 1:
                i = rng.randrange(size - 1)
                result[i], result[i + 1] = result[i + 1], result[i]
        return result
    raise TypeError(f"Unsupported annotation: {annotation!r}")


def _edges(annotation: Any) -> list[Any]:
    if annotation is int:
        return [0, 1, -1, 2**31 - 1, -(2**31)]
    if annotation is float:
        return [0.0, 1.0, -1.0, 1e-9, 1e9, -1e9]
    if annotation is bool:
        return [False, True]
    if annotation is str:
        return ["", "a", "aaa", " ", "\n", "абба", "a b"]
    if annotation is list or get_origin(annotation) is list:
        item = _item_type(annotation)
        if item is int:
            return [[], [0], [1], [-1], [1, 1], [1, 2, 3], [3, 2, 1],
                    [-3, 0, 3], [2, 1, 2], [2**31 - 1, -(2**31)]]
        values = _edges(item)
        return [[], [deepcopy(values[0])], [deepcopy(values[0]), deepcopy(values[0])],
                [deepcopy(values[1]), deepcopy(values[0])]]
    raise TypeError(f"Unsupported annotation: {annotation!r}")


@dataclass
class TestGenerator:
    task: Task
    seed: int = 0
    _counts: dict[int, int] = field(default_factory=dict, init=False, repr=False)
    _index: int = field(default=0, init=False, repr=False)

    def generate(self, size: int) -> TestCase:
        """One reproducible case per call; cycle patterns separately for each size."""
        _validate_size(size)
        index = self._index
        count = self._counts.get(size, 0)
        pattern = PATTERNS[count % len(PATTERNS)]
        # Store the individual case seed, not just the master seed.
        case_seed = random.Random(f"{self.seed}:{size}:{count}").getrandbits(64)
        rng = random.Random(case_seed)
        if self.task.input_schema is not None:
            case = _case(self.task.input_schema, size, case_seed, pattern)
            if self.task.reference is not None:
                params = list(inspect.signature(self.task.reference).parameters.values())
                required = [p for p in params if p.default is p.empty]
                if len(required) == 1 and required[0].kind == required[0].KEYWORD_ONLY:
                    case.kwargs = {required[0].name: case.args[0]}
                    case.args = ()
                inspect.signature(self.task.reference).bind(*case.args, **case.kwargs)
        else:
            case = self._from_annotations(size, case_seed, pattern, rng)
        # A single scalar input has no container length. For a sized integer
        # workload, use the requested n itself (within the declared domain).
        values = [*case.args, *case.kwargs.values()]
        if len(values) == 1 and type(values[0]) is int:
            if pattern == "boundary":
                case.size = abs(values[0])
            else:
                n = size
                if isinstance(self.task.input_schema, Integer):
                    schema = self.task.input_schema
                    n = max(schema.min, min(size, schema.max))
                if case.args:
                    case.args = (n,)
                else:
                    case.kwargs = dict.fromkeys(case.kwargs, n)
                case.size = abs(n)
        case.id = f"{self.task.name}:{self.seed}:{index}"
        self._index += 1
        self._counts[size] = count + 1
        return case

    def _from_annotations(self, size: int, case_seed: int, pattern: str, rng: random.Random) -> TestCase:
        ref = self.task.reference
        if ref is None:
            raise ValueError("Provide input_schema for a task without a reference")
        signature = inspect.signature(ref)
        hints = get_type_hints(ref)
        if any(p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD) for p in signature.parameters.values()):
            raise TypeError("Variadic signatures require an explicit input_schema")
        params = [p for p in signature.parameters.values() if p.default is p.empty]
        args, kwargs = [], {}
        for p in params:
            annotation = hints.get(p.name, p.annotation)
            if annotation is p.empty:
                if p.name in {"n", "k", "size", "count"}:
                    annotation = int
                elif p.name in {"text", "s", "word", "name"}:
                    annotation = str
                elif p.name in {"data", "arr", "array", "nums", "items", "seq", "values", "xs", "lst"} or len(params) == 1:
                    annotation = list[int]
            if not _supported(annotation):
                raise TypeError(f"Unsupported annotation for {p.name}: {annotation!r}")
            value = (deepcopy(rng.choice(_edges(annotation))) if pattern == "boundary"
                     else _random_value(annotation, rng, size, pattern))
            if p.kind == p.KEYWORD_ONLY:
                kwargs[p.name] = value
            else:
                args.append(value)
        signature.bind(*args, **kwargs)
        lengths = [len(v) for v in [*args, *kwargs.values()] if isinstance(v, (list, str, tuple))]
        return TestCase("", tuple(args), kwargs, pattern, max(lengths, default=size), case_seed)

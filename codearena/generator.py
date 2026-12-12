"""Random, edge, and annotation-driven test-case generation."""

from __future__ import annotations

import inspect
import random
import string
from copy import deepcopy
from types import UnionType
from typing import Any, Callable, Union, get_args, get_origin

from .executor import Case
from .registry import GeneratorPlugin, PluginMeta, Task, _normalize_annotation, function_hints


class IntGenerator(GeneratorPlugin):
    name = "int"

    def can_handle(self, annotation: Any) -> bool:
        return annotation is int

    def generate(self, annotation: Any, size: int, rng: random.Random, *, edge: bool = False) -> Any:
        span = max(size * 10, 10)
        if edge:
            return rng.choice([0, 1, -1, span, -span])
        return rng.randint(-span, span)

    def edge_cases(self, annotation: Any, size: int, rng: random.Random) -> list[Any]:
        span = max(size * 10, 10)
        return [0, 1, -1, span, -span]


class FloatGenerator(GeneratorPlugin):
    name = "float"

    def can_handle(self, annotation: Any) -> bool:
        return annotation is float

    def generate(self, annotation: Any, size: int, rng: random.Random, *, edge: bool = False) -> Any:
        if edge:
            return rng.choice([0.0, -0.0, 1.0, -1.0, 1e-9, 1e6])
        return rng.uniform(-float(size or 1), float(size or 1))

    def edge_cases(self, annotation: Any, size: int, rng: random.Random) -> list[Any]:
        return [0.0, 1.0, -1.0, 1e-9]


class BoolGenerator(GeneratorPlugin):
    name = "bool"

    def can_handle(self, annotation: Any) -> bool:
        return annotation is bool

    def generate(self, annotation: Any, size: int, rng: random.Random, *, edge: bool = False) -> Any:
        return rng.choice([True, False])

    def edge_cases(self, annotation: Any, size: int, rng: random.Random) -> list[Any]:
        return [True, False]


class StrGenerator(GeneratorPlugin):
    name = "str"

    def can_handle(self, annotation: Any) -> bool:
        return annotation is str

    def generate(self, annotation: Any, size: int, rng: random.Random, *, edge: bool = False) -> Any:
        n = 0 if edge and rng.random() < 0.3 else max(size, 1)
        alphabet = string.ascii_letters + string.digits
        return "".join(rng.choice(alphabet) for _ in range(n))

    def edge_cases(self, annotation: Any, size: int, rng: random.Random) -> list[Any]:
        return ["", "a", "A" * max(size, 1), "абв"]


class BytesGenerator(GeneratorPlugin):
    name = "bytes"

    def can_handle(self, annotation: Any) -> bool:
        return annotation is bytes

    def generate(self, annotation: Any, size: int, rng: random.Random, *, edge: bool = False) -> Any:
        n = 0 if edge else max(size, 1)
        return bytes(rng.randint(0, 255) for _ in range(n))


class ListGenerator(GeneratorPlugin):
    name = "list"

    def can_handle(self, annotation: Any) -> bool:
        annotation = _normalize_annotation(annotation)
        if isinstance(annotation, str) and annotation.startswith("list"):
            return True
        return annotation is list or get_origin(annotation) is list

    def _inner(self, annotation: Any) -> Any:
        args = get_args(annotation)
        return args[0] if args else int

    def generate(self, annotation: Any, size: int, rng: random.Random, *, edge: bool = False) -> Any:
        inner = self._inner(annotation)
        gen = find_generator(inner)
        n = size
        if edge:
            n = rng.choice([0, 1, size])
        return [gen.generate(inner, max(size, 1), rng) for _ in range(n)]

    def edge_cases(self, annotation: Any, size: int, rng: random.Random) -> list[Any]:
        inner = self._inner(annotation)
        gen = find_generator(inner)
        one = gen.generate(inner, 1, rng)
        many_same = [one] * max(size, 1)
        increasing = [gen.generate(inner, i + 1, rng) for i in range(max(size, 1))]
        decreasing = list(reversed(increasing))
        empty: list[Any] = []
        single = [one]
        return [empty, single, many_same, increasing, decreasing]


class TupleGenerator(GeneratorPlugin):
    name = "tuple"

    def can_handle(self, annotation: Any) -> bool:
        return annotation is tuple or get_origin(annotation) is tuple

    def generate(self, annotation: Any, size: int, rng: random.Random, *, edge: bool = False) -> Any:
        args = get_args(annotation)
        if not args or (len(args) == 2 and args[1] is Ellipsis):
            inner = args[0] if args else int
            gen = find_generator(inner)
            n = 1 if edge else max(size, 1)
            return tuple(gen.generate(inner, max(size, 1), rng) for _ in range(n))
        return tuple(find_generator(a).generate(a, size, rng, edge=edge) for a in args)


class DictGenerator(GeneratorPlugin):
    name = "dict"

    def can_handle(self, annotation: Any) -> bool:
        return annotation is dict or get_origin(annotation) is dict

    def generate(self, annotation: Any, size: int, rng: random.Random, *, edge: bool = False) -> Any:
        args = get_args(annotation)
        key_t, val_t = (args + (str, int))[:2] if args else (str, int)
        n = 0 if edge else max(size, 1)
        out = {}
        attempts = 0
        while len(out) < n and attempts < n * 5:
            k = find_generator(key_t).generate(key_t, size, rng)
            out[k] = find_generator(val_t).generate(val_t, size, rng)
            attempts += 1
        return out


def _is_optional(annotation: Any) -> bool:
    origin = get_origin(annotation)
    if origin is Union or origin is UnionType:
        return type(None) in get_args(annotation)
    return False


class OptionalGenerator(GeneratorPlugin):
    name = "optional"

    def can_handle(self, annotation: Any) -> bool:
        return _is_optional(annotation)

    def generate(self, annotation: Any, size: int, rng: random.Random, *, edge: bool = False) -> Any:
        inner = next(a for a in get_args(annotation) if a is not type(None))
        if edge or rng.random() < 0.2:
            return None
        return find_generator(inner).generate(inner, size, rng)


_NAME_HINTS_LIST = {
    "data",
    "arr",
    "array",
    "nums",
    "items",
    "seq",
    "values",
    "xs",
    "lst",
    "collection",
}


def infer_annotation(param: inspect.Parameter, hints: dict[str, Any] | None = None) -> Any:
    hints = hints or {}
    annotation = hints.get(param.name, param.annotation)
    annotation = _normalize_annotation(annotation)
    if annotation is not inspect.Parameter.empty and not isinstance(annotation, str):
        return annotation
    if param.name in _NAME_HINTS_LIST:
        return list[int]
    if param.name in {"n", "k", "size", "count", "capacity"}:
        return int
    if param.name in {"text", "s", "word", "name"}:
        return str
    return list[int]


def find_generator(annotation: Any) -> GeneratorPlugin:
    annotation = _normalize_annotation(annotation)
    if _is_optional(annotation):
        return OptionalGenerator()
    origin = get_origin(annotation)
    concrete = origin or annotation
    for cls in PluginMeta.plugins("generator"):
        inst = cls()
        if inst.name == "optional":
            continue
        try:
            if inst.can_handle(annotation) or inst.can_handle(concrete):
                return inst
        except Exception:
            continue
    # fallback: treat unknown as int
    return IntGenerator()


def _parameters(func: Callable) -> list[inspect.Parameter]:
    sig = inspect.signature(func)
    return [
        p
        for p in sig.parameters.values()
        if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)
        and p.kind != p.VAR_KEYWORD
    ]


def generate_args(
    func: Callable,
    size: int,
    rng: random.Random,
    *,
    edge: bool = False,
) -> tuple[tuple, dict]:
    args: list[Any] = []
    kwargs: dict[str, Any] = {}
    hints = function_hints(func)
    for param in _parameters(func):
        ann = infer_annotation(param, hints)
        value = find_generator(ann).generate(ann, size, rng, edge=edge)
        if param.kind == param.KEYWORD_ONLY:
            kwargs[param.name] = value
        else:
            args.append(value)
    return tuple(args), kwargs


def _edge_payloads(func: Callable, size: int, rng: random.Random) -> list[tuple[tuple, dict]]:
    params = _parameters(func)
    if not params:
        return [((), {})]
    hints = function_hints(func)
    payloads: list[tuple[tuple, dict]] = []
    # per-parameter edge values, others filled with a small random sample
    for idx, param in enumerate(params):
        ann = infer_annotation(param, hints)
        gen = find_generator(ann)
        edges = gen.edge_cases(ann, size, rng)
        for edge_val in edges:
            args: list[Any] = []
            kwargs: dict[str, Any] = {}
            for j, p in enumerate(params):
                other_ann = infer_annotation(p, hints)
                val = edge_val if j == idx else find_generator(other_ann).generate(
                    other_ann, max(size, 1), rng
                )
                if p.kind == p.KEYWORD_ONLY:
                    kwargs[p.name] = val
                else:
                    args.append(val)
            payloads.append((tuple(args), kwargs))
    return payloads


def generate_cases(
    task: Task,
    sizes: list[int],
    *,
    seed: int = 42,
    cases_per_size: int = 3,
    include_edges: bool = True,
    reference: Callable | None = None,
) -> list[Case]:
    """Build a reproducible suite of cases; fill `expected` via the reference."""
    rng = random.Random(seed)
    func = task.func
    ref = reference or func
    cases: list[Case] = []

    def evaluate_reference(args: tuple, kwargs: dict):
        ref_args, ref_kwargs = deepcopy((args, kwargs))
        return deepcopy(ref(*ref_args, **ref_kwargs))

    if task.generator is not None:
        for size in sizes:
            for _ in range(cases_per_size):
                produced = task.generator(size, rng)
                args, kwargs = deepcopy(_normalize_generated(produced))
                expected = evaluate_reference(args, kwargs)
                cases.append(Case(args=args, kwargs=kwargs, expected=expected, size=size, tag="random"))
        if include_edges:
            for size in (0, 1):
                produced = task.generator(size, rng)
                args, kwargs = deepcopy(_normalize_generated(produced))
                expected = evaluate_reference(args, kwargs)
                cases.append(Case(args=args, kwargs=kwargs, expected=expected, size=size, tag="edge"))
        return cases

    if include_edges:
        seen: set[str] = set()
        for args, kwargs in _edge_payloads(func, size=min(sizes) if sizes else 4, rng=rng):
            key = repr((args, kwargs))
            if key in seen:
                continue
            seen.add(key)
            expected = evaluate_reference(args, kwargs)
            size = _payload_size(args, kwargs)
            cases.append(Case(args=args, kwargs=kwargs, expected=expected, size=size, tag="edge"))

    for size in sizes:
        for i in range(cases_per_size):
            args, kwargs = generate_args(func, size, rng, edge=False)
            expected = evaluate_reference(args, kwargs)
            cases.append(
                Case(args=args, kwargs=kwargs, expected=expected, size=size, tag=f"n={size}/{i}")
            )
    return cases


def generate_payload_for_size(
    task: Task,
    size: int,
    seed: int,
) -> tuple[tuple, dict]:
    rng = random.Random(seed + size * 17)
    if task.generator is not None:
        return _normalize_generated(task.generator(size, rng))
    return generate_args(task.func, size, rng, edge=False)


def _normalize_generated(produced: Any) -> tuple[tuple, dict]:
    if isinstance(produced, tuple) and len(produced) == 2 and isinstance(produced[1], dict):
        args, kwargs = produced
        if isinstance(args, tuple):
            return args, kwargs
        return (args,), kwargs
    if isinstance(produced, tuple):
        return produced, {}
    return (produced,), {}


def _payload_size(args: tuple, kwargs: dict) -> int:
    values = list(args) + list(kwargs.values())
    best = 1
    for v in values:
        if isinstance(v, (list, tuple, str, dict, bytes)):
            best = max(best, len(v))
    return best

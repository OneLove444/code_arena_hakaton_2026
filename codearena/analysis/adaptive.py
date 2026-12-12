"""Adaptive worst-case search: compare same-size inputs, then mutate content."""

from __future__ import annotations

import random
from copy import deepcopy

from ..common.models import BenchmarkResult, TestCase


def _container_len(value: object) -> int | None:
    if isinstance(value, (list, tuple, bytes, str)):
        return len(value)
    return None


def _perturb(value: object, rng: random.Random) -> object:
    """Change content without changing length."""
    if isinstance(value, list) and len(value) >= 2:
        out = list(value)
        choice = rng.choice(("shuffle", "reverse", "duplicates", "rotate"))
        if choice == "reverse":
            out.reverse()
        elif choice == "duplicates":
            out[rng.randrange(len(out))] = deepcopy(out[rng.randrange(len(out))])
        elif choice == "rotate":
            shift = rng.randrange(1, len(out))
            out = out[shift:] + out[:shift]
        else:
            rng.shuffle(out)
        return out
    if isinstance(value, tuple) and len(value) >= 2:
        return tuple(_perturb(list(value), rng))
    if isinstance(value, str) and len(value) >= 2:
        chars = list(value)
        rng.shuffle(chars)
        return "".join(chars)
    if isinstance(value, bytes) and len(value) >= 2:
        data = bytearray(value)
        rng.shuffle(data)
        return bytes(data)
    return deepcopy(value)


class AdaptiveTesting:
    """Hunt inputs of a fixed size that make a solution slower."""

    def mutate(self, case: TestCase, seed: int) -> TestCase:
        """Return a same-size variant with shuffled or duplicated content."""
        rng = random.Random(seed)
        args = tuple(_perturb(value, rng) for value in case.args)
        kwargs = {key: _perturb(value, rng) for key, value in case.kwargs.items()}
        first = args[0] if args else None
        actual = _container_len(first)
        return TestCase(
            id=f"{case.id}:mut:{seed}",
            args=args,
            kwargs=kwargs,
            category="adaptive",
            size=case.size if actual is None else actual,
            seed=seed,
        )

    def select(
        self,
        samples: list[tuple[TestCase, BenchmarkResult]],
        count: int,
    ) -> list[TestCase]:
        """Pick the slowest inputs among those that share the largest size."""
        if count <= 0 or not samples:
            return []
        target = max(case.size for case, _result in samples)
        same_size = [(case, result) for case, result in samples if case.size == target]
        same_size.sort(key=lambda item: (-item[1].median_time, item[0].id))
        picked: list[TestCase] = []
        seen: set[str] = set()
        for case, _result in same_size:
            if case.id in seen:
                continue
            seen.add(case.id)
            picked.append(case)
            if len(picked) >= count:
                break
        return picked

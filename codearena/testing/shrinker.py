"""Bounded delta debugging; the caller owns execution and failure semantics."""
from collections.abc import Callable, Iterator
from copy import deepcopy
from dataclasses import replace
from typing import Any

from ..common.models import TestCase


def _simpler(value: Any) -> Iterator[Any]:
    if isinstance(value, (list, str)):
        n = len(value)
        # Try deleting the whole sequence, then chunks, then individual items.
        chunk = n
        while chunk > 0:
            for start in range(0, n, chunk):
                yield value[:start] + value[start + chunk:]
            chunk //= 2
        if isinstance(value, list):
            # Joint simplification preserves relationships such as duplicates.
            if value and all(type(item) is int for item in value) and any(value):
                yield [0] * n
            for i, item in enumerate(value):
                for smaller in _simpler(item):
                    yield value[:i] + [smaller] + value[i + 1:]
    elif type(value) is bool:
        if value:
            yield False
    elif type(value) is int and value:
        # Only strictly smaller magnitudes: prevents oscillation.
        sign = 1 if value > 0 else -1
        candidates = (0, sign, 2 * sign, sign * (abs(value) // 2))
        seen = set()
        for candidate in candidates:
            if abs(candidate) < abs(value) and candidate not in seen:
                seen.add(candidate)
                yield candidate
    elif type(value) is float and value != 0.0:
        # 0.0 is a strict simplification (NaN/inf also terminate).
        yield 0.0


def _with_size(case: TestCase) -> TestCase:
    lengths = [len(v) for v in [*case.args, *case.kwargs.values()]
               if isinstance(v, (list, str, tuple, dict, bytes))]
    return replace(case, size=max(lengths, default=case.size))


def _candidates(case: TestCase) -> Iterator[TestCase]:
    for i, value in enumerate(case.args):
        for smaller in _simpler(value):
            yield _with_size(replace(case, args=case.args[:i] + (smaller,) + case.args[i+1:]))
    for name, value in case.kwargs.items():
        for smaller in _simpler(value):
            kwargs = dict(case.kwargs)
            kwargs[name] = smaller
            yield _with_size(replace(case, kwargs=kwargs))


class Shrinker:
    def __init__(self, max_attempts: int = 200):
        if type(max_attempts) is not int or max_attempts < 0:
            raise ValueError("max_attempts must be a non-negative integer")
        self.max_attempts = max_attempts
        self.attempts = 0
        self.budget_exhausted = False

    def shrink(self, case: TestCase, fails: Callable[[TestCase], bool]) -> TestCase:
        """Keep the best input for which fails is True, including original ID/seed.

        The predicate must reject invalid inputs and different failure categories.
        It must use the team's isolated executor for potentially hanging code.
        """
        current = deepcopy(case)
        self.attempts = 0
        self.budget_exhausted = False
        if not fails(deepcopy(current)):
            return current
        while True:
            for candidate in _candidates(current):
                if self.attempts >= self.max_attempts:
                    self.budget_exhausted = True
                    return current
                self.attempts += 1
                if fails(deepcopy(candidate)):
                    current = candidate
                    break
            else:
                return current

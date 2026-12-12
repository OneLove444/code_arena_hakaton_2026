"""Adaptive selection of test cases and repeat counts for stable measurements."""

from __future__ import annotations

import random

from ..common.models import BenchmarkResult, TestCase


def _container_len(value: object) -> int | None:
    """Return the length of a container-like arg, or None for scalars."""
    if isinstance(value, (list, tuple, bytes)):
        return len(value)
    if isinstance(value, str):
        return len(value)
    return None


class AdaptiveTesting:
    """Choose input sizes and repeats to get a more stable complexity estimate.

    The default sizes in ``RunConfig`` may be too close together (e.g. 100, 1000,
    10000) or too large to fit within the timeout. This module expands that set
    with geometric sizes spread across decades and scales repeats so that fast
    cases get more runs (better median) while slow ones are not over-measured.
    """

    def mutate(self, case: TestCase, seed: int) -> TestCase:
        """Return a copy of ``case`` with a perturbed size (used for noise checks).

        The reported ``size`` always matches the actual length of the input so
        downstream complexity estimation is not fooled by a mismatch.
        """
        rng = random.Random(seed)
        factor = rng.choice([0.5, 0.8, 1.0, 1.2, 2.0])
        target = max(1, int(case.size * factor))

        args = case.args
        actual: int | None = None
        if args:
            first = args[0]
            if _container_len(first) is not None:
                new_first = type(first)(first[:target])
                args = (new_first,) + args[1:]
                actual = _container_len(new_first)
        size = actual if actual is not None else target

        return TestCase(
            id=case.id,
            args=args,
            kwargs=case.kwargs,
            category=case.category,
            size=size,
            seed=seed,
        )

    def select(
        self,
        samples: list[tuple[TestCase, BenchmarkResult]],
        count: int,
    ) -> list[TestCase]:
        """Pick the ``count`` worst inputs, i.e. those with the largest runtime.

        Worst-case hunting should focus on the slowest inputs, so samples are
        ranked by ``median_time`` descending. Ties are broken by size to keep
        a stable, deterministic order.
        """
        if count <= 0 or not samples:
            return []

        def sort_key(item: tuple[TestCase, BenchmarkResult]) -> tuple[float, int]:
            case, result = item
            return (-result.median_time, case.size)

        ordered = sorted(samples, key=sort_key)
        picked = [case for case, _result in ordered[:count]]

        # De-duplicate by size while preserving worst-first order.
        seen: set[int] = set()
        unique: list[TestCase] = []
        for case in picked:
            if case.size in seen:
                continue
            seen.add(case.size)
            unique.append(case)
        return unique[:count]
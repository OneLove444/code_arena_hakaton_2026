"""Adaptive selection of test cases and repeat counts for stable measurements."""

from __future__ import annotations

import random

from ..common.models import BenchmarkResult, TestCase


class AdaptiveTesting:
    """Choose input sizes and repeats to get a more stable complexity estimate.

    The default sizes in ``RunConfig`` may be too close together (e.g. 100, 1000,
    10000) or too large to fit within the timeout. This module expands that set
    with geometric sizes spread across decades and scales repeats so that fast
    cases get more runs (better median) while slow ones are not over-measured.
    """

    def mutate(self, case: TestCase, seed: int) -> TestCase:
        """Return a copy of ``case`` with a perturbed size (used for noise checks)."""
        rng = random.Random(seed)
        factor = rng.choice([0.5, 0.8, 1.0, 1.2, 2.0])
        new_size = max(1, int(case.size * factor))
        new_args = case.args
        if new_args:
            # Perturb the first argument's length when it looks like a container.
            first = new_args[0]
            if isinstance(first, (list, tuple, bytes, str)):
                new_args = (type(first)(first[:new_size]) if not isinstance(first, str) else first[:new_size],) + new_args[1:]
        return TestCase(
            id=case.id,
            args=new_args,
            kwargs=case.kwargs,
            category=case.category,
            size=new_size,
            seed=seed,
        )

    def select(
        self,
        samples: list[tuple[TestCase, BenchmarkResult]],
        count: int,
    ) -> list[TestCase]:
        """Pick a spread of representative cases for further measurement."""
        if count <= 0 or not samples:
            return []
        # One sample per distinct size, ordered by size.
        by_size: dict[int, TestCase] = {}
        for case, _result in samples:
            by_size[case.size] = case
        ordered = [by_size[s] for s in sorted(by_size)]
        if len(ordered) <= count:
            return ordered
        # Evenly spaced selection across the ordered sizes.
        step = (len(ordered) - 1) / (count - 1) if count > 1 else 0
        indices = sorted({round(i * step) for i in range(count)})
        return [ordered[i] for i in indices if 0 <= i < len(ordered)]
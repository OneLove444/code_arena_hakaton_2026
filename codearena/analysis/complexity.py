"""Empirical asymptotic-complexity estimation for a solution."""

from __future__ import annotations

from ..common.models import BenchmarkResult, ComplexityEstimate
from ..complexity import estimate_complexity
from ..registry import ProfilePoint


class ComplexityAnalyzer:
    """Estimate asymptotic complexity from (size, median_time) samples.

    Delegates the curve fitting to :func:`codearena.complexity.estimate_complexity`,
    which compares measured runtimes against candidate models (O(1), O(log n),
    O(n), O(n log n), O(n²), O(n³), O(2^n)) and picks the best fit by relative
    error. This is an approximate guess, not a mathematical proof.
    """

    def estimate(self, samples: list[BenchmarkResult]) -> ComplexityEstimate:
        if not samples:
            return ComplexityEstimate("", "", "unknown", float("inf"))

        solution_id = samples[0].solution_id
        category = samples[0].category
        # A complexity curve is only meaningful for one algorithm and one
        # category of inputs — never mix different solutions or categories.
        for b in samples[1:]:
            if b.solution_id != solution_id or b.category != category:
                raise ValueError(
                    "samples must share the same solution_id and category: "
                    f"got {b.solution_id}/{b.category}, expected "
                    f"{solution_id}/{category}"
                )

        points = [
            ProfilePoint(size=b.size, time_ms=b.median_time * 1000.0, memory_kb=0.0)
            for b in samples
        ]
        model, _scores = estimate_complexity(points)

        return ComplexityEstimate(
            solution_id=solution_id,
            category=category,
            model=model or "unknown",
            error=min(_scores.values()) if _scores else float("inf"),
        )
"""Rank eligible solutions by a weighted mix of time and memory."""

from __future__ import annotations

import math

from .common.enums import Status
from .registry import MetricPlugin, PluginMeta, RunResult, SolutionResult


class TimeMetric(MetricPlugin):
    name = "time"
    weight = 0.7

    def compute(self, solution_result: SolutionResult) -> float:
        point = max(solution_result.profile, key=lambda p: p.size, default=None)
        return point.time_ms if point else math.inf


class MemoryMetric(MetricPlugin):
    name = "memory"
    weight = 0.3

    def compute(self, solution_result: SolutionResult) -> float:
        if not solution_result.profile:
            return float("inf")
        mems = [p.memory_kb for p in solution_result.profile if math.isfinite(p.memory_kb)]
        return max(mems) if mems else float("inf")


PRESETS: dict[str, dict[str, float]] = {
    "speed": {"time": 1.0, "memory": 0.0},
    "memory": {"time": 0.0, "memory": 1.0},
    "balanced": {"time": 0.5, "memory": 0.5},
    "default": {"time": 0.7, "memory": 0.3},
}


def _normalize(values: list[float]) -> list[float]:
    finite = [v for v in values if math.isfinite(v)]
    if not finite:
        return [1.0] * len(values)
    lo, hi = min(finite), max(finite)
    if math.isclose(lo, hi):
        return [0.0 if math.isfinite(v) else 1.0 for v in values]
    span = hi - lo
    return [1.0 if not math.isfinite(v) else (v - lo) / span for v in values]


def resolve_weights(weights: dict[str, float] | str | None) -> dict[str, float]:
    if weights is None:
        return dict(PRESETS["default"])
    if isinstance(weights, str):
        if weights not in PRESETS:
            raise ValueError(f"unknown ranking preset {weights!r}, expected {list(PRESETS)}")
        return dict(PRESETS[weights])
    total = sum(max(v, 0.0) for v in weights.values()) or 1.0
    return {k: max(v, 0.0) / total for k, v in weights.items()}

def check_measurements(
    solution: SolutionResult,
    required_sizes: set[int] | None = None,
) -> None:
    if solution.eligible:
        if (
            solution.status not in (None, Status.SUCCESS)
            or solution.error
            or solution.timeout
            or solution.crashed
            or not 0 < solution.passed == solution.total
        ):
            solution.eligible = False

        elif not solution.profile or any(
            not (
                0 <= p.time_ms < math.inf
                and 0 <= p.memory_kb < math.inf
            )
            for p in solution.profile
        ):
            solution.eligible = False
            solution.error = "Нет полного замера времени и памяти"

        elif required_sizes is not None:
            measured_sizes = {p.size for p in solution.profile}

            if not required_sizes or measured_sizes != required_sizes:
                solution.eligible = False
                solution.error = (
                    "Неполный или некорректный набор измерений. "
                    f"Ожидались размеры: {sorted(required_sizes)}. "
                    f"Получены: {sorted(measured_sizes)}."
                )

            elif len(solution.profile) != len(measured_sizes):
                solution.eligible = False
                solution.error = "Обнаружены повторяющиеся размеры в профиле"

    if not solution.eligible:
        solution.rank = solution.score = None
        
def expected_sizes(result: RunResult) -> set[int]:
    experiment = result.extra.get("experiment", {})
    category = result.extra.get("category", "")

    cases = experiment.get("benchmark_cases", [])
    benchmarks = experiment.get("benchmarks", [])

    if cases or benchmarks:
        return {
            item["size"]
            for item in [*cases, *benchmarks]
            if not category or item["category"] == category
        }

    return set(result.sizes)

def rank_solutions(
    solutions: list[SolutionResult],
    weights: dict[str, float] | str | None = None,
    extra_metrics: list | None = None,
    required_sizes: set[int] | None = None,
) -> list[SolutionResult]:
    weights = resolve_weights(weights)

    for solution in solutions:
        check_measurements(solution)

    if required_sizes is None:
        required_sizes = {
            point.size
            for solution in solutions
            if solution.eligible
            for point in solution.profile
        }

    for solution in solutions:
        check_measurements(solution, required_sizes)

    eligible = [s for s in solutions if s.eligible]

    metric_classes = {
        cls.name: cls for cls in PluginMeta.plugins("metric") if getattr(cls, "name", "")
    }
    extras = {m.name: m for m in (extra_metrics or []) if getattr(m, "name", "")}
    unknown = weights.keys() - metric_classes.keys() - extras.keys()
    if unknown:
        raise ValueError(f"Unknown ranking metric: {', '.join(sorted(unknown))}")
    if not eligible:
        return solutions
    raw: dict[str, list[float]] = {}
    for metric_name in weights:
        if metric_name in extras:
            metric = extras[metric_name]
            raw[metric_name] = [metric.compute(s) for s in eligible]
            continue
        cls = metric_classes[metric_name]
        metric = cls()
        raw[metric_name] = [metric.compute(s) for s in eligible]

    normalized = {name: _normalize(vals) for name, vals in raw.items()}

    scores: list[float] = []
    for i, sol in enumerate(eligible):
        score = 0.0
        for name, weight in weights.items():
            if name in normalized:
                score += weight * normalized[name][i]
        sol.score = score
        scores.append(score)

    order = sorted(range(len(eligible)), key=lambda i: scores[i])
    for place, idx in enumerate(order, start=1):
        eligible[idx].rank = place

    return solutions

def apply_ranking(
    result: RunResult,
    weights: dict[str, float] | str | None = None,
    extra_metrics: list | None = None,
) -> RunResult:
    result.weights = resolve_weights(
        weights if weights is not None else result.weights
    )

    rank_solutions(
        result.solutions,
        result.weights,
        extra_metrics=extra_metrics,
        required_sizes=expected_sizes(result),
    )

    result.solutions.sort(
        key=lambda s: (s.rank is None, s.rank or 0, s.name)
    )

    return result

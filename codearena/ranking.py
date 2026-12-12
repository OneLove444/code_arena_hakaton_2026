"""Rank eligible solutions by a weighted mix of time and memory."""

from __future__ import annotations

import math

from .registry import MetricPlugin, PluginMeta, RunResult, SolutionResult


class TimeMetric(MetricPlugin):
    name = "time"
    weight = 0.7

    def compute(self, solution_result: SolutionResult) -> float:
        if not solution_result.profile:
            return float("inf")
        times = [p.time_ms for p in solution_result.profile if math.isfinite(p.time_ms)]
        if not times:
            return float("inf")
        # Prefer the largest-size sample so complexity differences show up.
        finite = [p.time_ms for p in solution_result.profile if math.isfinite(p.time_ms)]
        return finite[-1]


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
    return [0.0 if not math.isfinite(v) else (v - lo) / span for v in values]


def resolve_weights(weights: dict[str, float] | str | None) -> dict[str, float]:
    if weights is None:
        return dict(PRESETS["default"])
    if isinstance(weights, str):
        if weights not in PRESETS:
            raise ValueError(f"unknown ranking preset {weights!r}, expected {list(PRESETS)}")
        return dict(PRESETS[weights])
    total = sum(max(v, 0.0) for v in weights.values()) or 1.0
    return {k: max(v, 0.0) / total for k, v in weights.items()}


def rank_solutions(
    solutions: list[SolutionResult],
    weights: dict[str, float] | str | None = None,
    extra_metrics: list | None = None,
) -> list[SolutionResult]:
    """Mutate and return solutions with rank/score. Ineligible stay unranked."""
    weights = resolve_weights(weights)
    eligible = [s for s in solutions if s.eligible]
    ineligible = [s for s in solutions if not s.eligible]

    for s in ineligible:
        s.rank = None
        s.score = None

    if not eligible:
        return solutions

    metric_classes = {
        cls.name: cls for cls in PluginMeta.plugins("metric") if getattr(cls, "name", "")
    }
    extras = {m.name: m for m in (extra_metrics or []) if getattr(m, "name", "")}
    raw: dict[str, list[float]] = {}
    for metric_name in weights:
        if metric_name in extras:
            metric = extras[metric_name]
            raw[metric_name] = [metric.compute(s) for s in eligible]
            continue
        cls = metric_classes.get(metric_name)
        if cls is None:
            continue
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
    result.weights = resolve_weights(weights if weights is not None else result.weights)
    rank_solutions(result.solutions, result.weights, extra_metrics=extra_metrics)
    result.solutions.sort(key=lambda s: (s.rank is None, s.rank or 0, s.name))
    return result

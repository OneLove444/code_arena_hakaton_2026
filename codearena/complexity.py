"""Empirical asymptotic-complexity guess from (n, time) samples.

The fit uses the model ``t(n) = a * f(n) + b`` for every candidate ``f``,
so a constant overhead ``b`` (e.g. Python startup or argument copying) does
not mask the asymptotic term. The reported ``scores`` are *actual* fit errors;
selection heuristics (flat-data and 2^n fallbacks) never rewrite them.
"""

from __future__ import annotations

import math
from typing import Callable

from .registry import ProfilePoint

ComplexityFn = Callable[[float], float]

CANDIDATES: dict[str, ComplexityFn] = {
    "O(1)": lambda n: 1.0,
    "O(log n)": lambda n: math.log2(max(n, 2.0)),
    "O(n)": lambda n: n,
    "O(n log n)": lambda n: n * math.log2(max(n, 2.0)),
    "O(n²)": lambda n: n * n,
    "O(n³)": lambda n: n * n * n,
    "O(2^n)": lambda n: 2.0 ** min(n, 30.0),
}

# At least three distinct sizes are needed to separate an intercept model
# (a*f + b) from noise. Fewer points mean the estimate is not trustworthy.
MIN_POINTS = 3
# Above this average relative error no candidate is a good fit.
MAX_ERROR = 0.5
# When the best non-O(1) model has a negligible slope, the data is flat and
# O(1) is the honest answer; we still keep O(1)'s *actual* error in scores.
FLAT_SLOPE_FRACTION = 0.2


def _fit(sizes: list[float], times: list[float], fn: ComplexityFn) -> tuple[float, float, float]:
    """Least-squares fit of ``times ≈ a*f(n)+b``; returns (error, a, b).

    Relative error is ``mean(|t - (a*f+b)| / max(t, pred, eps))`` so every
    sample counts equally regardless of its absolute magnitude.
    """
    fvals = [fn(n) for n in sizes]
    n = len(fvals)
    s_f = sum(fvals)
    s_t = sum(times)
    s_ff = sum(v * v for v in fvals)
    s_ft = sum(v * t for v, t in zip(fvals, times))
    denom = n * s_ff - s_f * s_f
    if denom <= 1e-12:  # f is (nearly) constant, e.g. O(1)
        a = 0.0
        b = s_t / n
    else:
        a = (n * s_ft - s_f * s_t) / denom
        b = (s_t - a * s_f) / n
    errors = []
    for t, v in zip(times, fvals):
        predicted = a * v + b
        errors.append(abs(t - predicted) / max(abs(t), abs(predicted), 1e-12))
    return (sum(errors) / len(errors)), a, b


def estimate_complexity(points: list[ProfilePoint]) -> tuple[str | None, dict[str, float]]:
    """Return (best label, error-by-label). None means not enough data/confidence."""
    usable = [
        p for p in points if math.isfinite(p.time_ms) and p.time_ms > 0 and p.size > 0
    ]
    if len({p.size for p in usable}) < MIN_POINTS:
        return None, {}

    sizes = [float(p.size) for p in usable]
    times = [p.time_ms for p in usable]

    scores: dict[str, float] = {}
    params: dict[str, tuple[float, float]] = {}
    for label, fn in CANDIDATES.items():
        err, a, b = _fit(sizes, times, fn)
        scores[label] = err
        params[label] = (a, b)

    best_label = min(scores, key=scores.get)

    # Flat-data heuristic: if the winning non-O(1) model has a negligible slope
    # relative to its intercept, the runtime is effectively constant. O(1)'s
    # error in `scores` is its real deviation from the mean, never rewritten.
    if best_label != "O(1)":
        a, b = params[best_label]
        f_at_max = CANDIDATES[best_label](max(sizes))
        slope_share = (a * f_at_max) / (abs(b) + 1e-9)
        if abs(slope_share) <= FLAT_SLOPE_FRACTION and scores["O(1)"] <= scores[best_label] * 1.5 + 0.05:
            best_label = "O(1)"

    # 2^n is a last resort — only pick it if it is much better and n is small.
    if best_label == "O(2^n)" and max(sizes) > 20:
        for label, err in sorted(scores.items(), key=lambda kv: kv[1]):
            if label != "O(2^n)":
                best_label = label
                break

    if scores[best_label] > MAX_ERROR:
        return None, scores
    return best_label, scores
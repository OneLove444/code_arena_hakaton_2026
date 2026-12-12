"""Empirical asymptotic-complexity guess from (n, time) samples."""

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


def _relative_error(sizes: list[float], times: list[float], fn: ComplexityFn) -> float:
    """How well `times ≈ a * f(n)` with a fitted by median ratio."""
    ratios = []
    for n, t in zip(sizes, times):
        f = fn(n)
        if f <= 0:
            continue
        ratios.append(t / f)
    if not ratios:
        return float("inf")
    ratios.sort()
    a = ratios[len(ratios) // 2]
    if a <= 0:
        return float("inf")
    errors = []
    for n, t in zip(sizes, times):
        predicted = a * fn(n)
        if predicted <= 0:
            errors.append(1.0)
            continue
        errors.append(abs(t - predicted) / max(t, predicted, 1e-12))
    return sum(errors) / len(errors)


def estimate_complexity(points: list[ProfilePoint]) -> tuple[str | None, dict[str, float]]:
    """Return (best label, error-by-label). Smaller error is a better fit."""
    usable = [
        p
        for p in points
        if math.isfinite(p.time_ms) and p.time_ms > 0 and p.size > 0
    ]
    if len(usable) < 2:
        return None, {}

    sizes = [float(p.size) for p in usable]
    times = [p.time_ms for p in usable]

    # If runtime barely grows, prefer O(1) unless a linear fit is clearly better.
    growth = max(times) / max(min(times), 1e-9)
    scores = {label: _relative_error(sizes, times, fn) for label, fn in CANDIDATES.items()}

    if growth < 1.8:
        scores["O(1)"] = min(scores.get("O(1)", 1.0), 0.05)

    # 2^n is a last resort - only pick it if it is *much* better and n is small.
    ranked = sorted(scores.items(), key=lambda kv: kv[1])
    best_label, best_err = ranked[0]
    if best_label == "O(2^n)" and max(sizes) > 20:
        for label, err in ranked:
            if label != "O(2^n)":
                best_label, best_err = label, err
                break
        scores["O(2^n)"] = max(scores["O(2^n)"], best_err + 0.1)

    if best_err > 0.85:
        return None, scores
    return best_label, scores

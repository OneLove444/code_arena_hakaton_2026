from __future__ import annotations

from codearena.complexity import estimate_complexity
from codearena.registry import ProfilePoint


def _pts(pairs):
    return [ProfilePoint(size=n, time_ms=t, memory_kb=1.0) for n, t in pairs]


def test_nlogn_like():
    import math

    pairs = [(n, n * math.log2(n)) for n in (32, 64, 128, 256, 512)]
    label, scores = estimate_complexity(_pts(pairs))
    assert label == "O(n log n)"
    assert scores[label] <= min(scores.values()) + 1e-9


def test_constant():
    pairs = [(10, 1.0), (100, 1.02), (1000, 0.98), (5000, 1.01)]
    label, _ = estimate_complexity(_pts(pairs))
    assert label == "O(1)"


def test_too_few_points():
    label, scores = estimate_complexity(_pts([(10, 1.0)]))
    assert label is None
    assert scores == {}

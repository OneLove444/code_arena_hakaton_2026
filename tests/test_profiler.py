from __future__ import annotations

from codearena.complexity import estimate_complexity
from codearena.profiler import median, profile_solution
from codearena.registry import ProfilePoint


def cheap_sort(data: list[int]) -> list[int]:
    return sorted(data)


def hog_sort(data: list[int]) -> list[int]:
    copies = [list(data) for _ in range(40)]
    return sorted(copies[-1])


def test_median():
    assert median([1.0, 3.0, 2.0]) == 2.0
    assert median([]) == float("inf")


def test_profile_memory_hog_uses_more():
    payload = (list(range(80)),)
    payloads = [(80, payload, {})]
    cheap = profile_solution(cheap_sort, payloads, timeout=3.0, repeats=2)
    hog = profile_solution(hog_sort, payloads, timeout=3.0, repeats=2)
    assert cheap[0].memory_kb < hog[0].memory_kb
    assert cheap[0].time_ms < float("inf")


def test_complexity_n_vs_n2():
    linear = [ProfilePoint(size=n, time_ms=float(n), memory_kb=1) for n in (10, 50, 100, 200)]
    quadratic = [ProfilePoint(size=n, time_ms=float(n * n), memory_kb=1) for n in (10, 50, 100, 200)]
    lin_label, _ = estimate_complexity(linear)
    quad_label, _ = estimate_complexity(quadratic)
    assert lin_label == "O(n)"
    assert quad_label == "O(n²)"

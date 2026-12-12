"""Timing, peak-memory, and cProfile snapshots."""

from __future__ import annotations

import cProfile
import io
import pstats
import statistics
from typing import Callable

from .executor import IsolatedSession
from .registry import ProfilePoint


def median(values: list[float]) -> float:
    if not values:
        return float("inf")
    return float(statistics.median(values))


def profile_solution(
    func: Callable,
    payloads: list[tuple[int, tuple, dict]],
    *,
    timeout: float = 5.0,
    repeats: int = 3,
) -> list[ProfilePoint]:
    """Measure time and memory separately, sequentially, on the same payloads.

    Fair timing requires a quiet machine and a single worker. Memory is traced
    with tracemalloc (Python allocations only).
    """
    points: list[ProfilePoint] = []
    with IsolatedSession(func, timeout=timeout) as session:
        for size, args, kwargs in payloads:
            times: list[float] = []
            timed_out = False
            for _ in range(max(repeats, 1)):
                timed = session.run(args, kwargs, timeout=timeout, measure_memory=False)
                if timed.timed_out:
                    timed_out = True
                    break
                if timed.elapsed_s is None:
                    continue
                times.append(timed.elapsed_s * 1000.0)
            if timed_out or not times:
                points.append(ProfilePoint(size=size, time_ms=float("inf"), memory_kb=float("inf")))
                continue
            mem = session.run(args, kwargs, timeout=timeout, measure_memory=True)
            peak_kb = (mem.peak_memory_bytes or 0) / 1024.0
            points.append(ProfilePoint(size=size, time_ms=median(times), memory_kb=peak_kb))
    return points


def hotspot_report(func: Callable, args: tuple, kwargs: dict, *, limit: int = 12) -> str:
    """Run cProfile in-process (trusted, short call) and return top stats."""
    profiler = cProfile.Profile()
    profiler.enable()
    try:
        func(*args, **kwargs)
    finally:
        profiler.disable()
    stream = io.StringIO()
    stats = pstats.Stats(profiler, stream=stream)
    stats.strip_dirs().sort_stats("cumulative").print_stats(limit)
    return stream.getvalue()

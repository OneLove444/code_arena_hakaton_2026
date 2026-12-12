"""Tests for the codearena.analysis package (Profiler, Benchmark, ...)."""

from __future__ import annotations

import math

import pytest

from codearena.analysis.adaptive import AdaptiveTesting
from codearena.analysis.benchmark import Benchmark
from codearena.analysis.complexity import ComplexityAnalyzer
from codearena.analysis.profiler import Profiler, median
from codearena.common.models import BenchmarkResult, ExecutionResult, RunConfig, TestCase
from codearena.core.solution import Solution


def constant(n: int) -> int:
    return 42


def linear(data: list[int]) -> int:
    return sum(data)


def quadratic(data: list[int]) -> int:
    return sum(i * j for i in data for j in data)


def memory_hog(data: list[int]) -> list[int]:
    copies = [list(data) for _ in range(50)]
    return sorted(copies[-1])


def hang(data: list[int]) -> list[int]:
    while True:
        pass


def _case(size: int = 100, args: tuple | None = None, seed: int = 0) -> TestCase:
    return TestCase("t", args or (list(range(size)),), {}, "random", size, seed)


# ---------------------------------------------------------------------------
# median
# ---------------------------------------------------------------------------

def test_median_empty():
    assert median([]) == float("inf")


def test_median_single():
    assert median([5.0]) == 5.0


def test_median_even_count():
    assert median([1.0, 2.0, 3.0, 4.0]) == 2.5


# ---------------------------------------------------------------------------
# Profiler
# ---------------------------------------------------------------------------

def test_profiler_measures_time_and_memory():
    cfg = RunConfig(timeout=3.0)
    sol = Solution("linear", "sum", linear)
    timed = Profiler().measure_time(sol, _case(5000), cfg)
    assert timed.status.value == "SUCCESS"
    assert timed.duration is not None and timed.duration >= 0

    mem = Profiler().measure_memory(sol, _case(5000), cfg)
    assert mem.peak_memory is not None and mem.peak_memory >= 0


def test_profiler_memory_hog_uses_more():
    cfg = RunConfig(timeout=3.0)
    cheap = Profiler().measure_memory(Solution("cheap", "sum", linear), _case(200), cfg)
    hog = Profiler().measure_memory(Solution("hog", "sum", memory_hog), _case(200), cfg)
    assert hog.peak_memory > cheap.peak_memory


def test_profiler_timeout_does_not_raise():
    # Timeout generous enough for the subprocess to spawn, short enough to trip.
    cfg = RunConfig(timeout=1.0)
    result = Profiler().measure_time(Solution("hang", "sum", hang), _case(), cfg)
    assert result.status.value == "TIME_LIMIT_EXCEEDED"


def test_profiler_report():
    sol = Solution("constant", "c", constant)
    report = Profiler().profile(sol, _case(), RunConfig(timeout=3.0))
    assert "SUCCESS" in report
    assert "time" in report


# ---------------------------------------------------------------------------
# Benchmark
# ---------------------------------------------------------------------------

def test_benchmark_summarize_median_and_max_peak():
    runs = [
        ExecutionResult("t", "x", "SUCCESS", duration=1.0, peak_memory=10),
        ExecutionResult("t", "x", "SUCCESS", duration=3.0, peak_memory=20),
        ExecutionResult("t", "x", "SUCCESS", duration=2.0, peak_memory=30),
    ]
    result = Benchmark().summarize(_case(), runs)
    assert result.median_time == 2.0
    assert result.peak_memory == 30  # max, not median
    assert result.repeats == 3
    assert result.solution_id == "x"


def test_benchmark_summarize_excludes_failures():
    runs = [
        ExecutionResult("t", "x", "SUCCESS", duration=1.0, peak_memory=10),
        ExecutionResult("t", "x", "TIME_LIMIT_EXCEEDED", duration=None, peak_memory=None),
        ExecutionResult("t", "x", "RUNTIME_ERROR", duration=9.0, peak_memory=500),
    ]
    result = Benchmark().summarize(_case(), runs)
    assert result.median_time == 1.0
    assert result.peak_memory == 10
    assert result.repeats == 1


def test_benchmark_summarize_empty():
    result = Benchmark().summarize(_case(), [])
    assert result.median_time == float("inf")
    assert result.peak_memory == 0
    assert result.repeats == 0


def test_benchmark_run_collects_times():
    cfg = RunConfig(timeout=3.0, repeats=3)
    result = Benchmark().run(Solution("linear", "sum", linear), _case(1000), cfg)
    assert result.repeats == 3
    assert result.median_time >= 0
    assert result.peak_memory >= 0


# ---------------------------------------------------------------------------
# ComplexityAnalyzer
# ---------------------------------------------------------------------------

def _bm(n: int, ms: float) -> BenchmarkResult:
    return BenchmarkResult("x", n, "random", ms, 1024, 3)


def test_complexity_linear():
    samples = [_bm(10, 0.01), _bm(50, 0.05), _bm(100, 0.1), _bm(200, 0.2)]
    est = ComplexityAnalyzer().estimate(samples)
    assert est.model == "O(n)"


def test_complexity_quadratic():
    samples = [_bm(10, 0.01), _bm(50, 0.25), _bm(100, 1.0), _bm(200, 4.0)]
    est = ComplexityAnalyzer().estimate(samples)
    assert est.model == "O(n²)"


def test_complexity_constant():
    samples = [_bm(10, 0.01), _bm(50, 0.011), _bm(100, 0.0105), _bm(200, 0.011)]
    est = ComplexityAnalyzer().estimate(samples)
    assert est.model == "O(1)"


def test_complexity_insufficient_data():
    # Two points are not enough for a trustworthy curve -> unknown, inf error.
    samples = [_bm(10, 0.01), _bm(50, 0.05)]
    est = ComplexityAnalyzer().estimate(samples)
    assert est.model == "unknown"
    assert math.isinf(est.error)


def test_complexity_empty():
    est = ComplexityAnalyzer().estimate([])
    assert est.model == "unknown"
    assert math.isinf(est.error)


def test_complexity_rejects_mixed_solutions():
    samples = [_bm(10, 0.01), BenchmarkResult("other", 50, "random", 0.1, 1024, 3)]
    with pytest.raises(ValueError):
        ComplexityAnalyzer().estimate(samples)


def test_complexity_rejects_mixed_categories():
    samples = [_bm(10, 0.01), BenchmarkResult("x", 50, "sorted", 0.1, 1024, 3)]
    with pytest.raises(ValueError):
        ComplexityAnalyzer().estimate(samples)


# ---------------------------------------------------------------------------
# AdaptiveTesting
# ---------------------------------------------------------------------------

def test_adaptive_mutate_perturbs_size():
    case = _case(100)
    mutated = AdaptiveTesting().mutate(case, seed=7)
    assert mutated.size > 0
    assert isinstance(mutated.size, int)


def test_adaptive_mutate_size_matches_actual():
    # Reported size must equal the actual length of the container input.
    for seed in range(5):
        case = _case(100)
        mutated = AdaptiveTesting().mutate(case, seed=seed)
        assert len(mutated.args[0]) == mutated.size


def test_adaptive_mutate_scalar_keeps_size():
    case = TestCase("t", (42,), {}, "scalar", 42, 0)
    mutated = AdaptiveTesting().mutate(case, seed=1)
    assert mutated.size >= 1
    assert mutated.args[0] == 42  # scalar untouched


def test_adaptive_select_picks_slowest():
    # Worst-case hunting must rank by runtime, not size.
    samples = [
        (TestCase("fast", ([0] * 10,), {}, "r", 10, 0), _bm(10, 0.1)),
        (TestCase("slow", ([0] * 5,), {}, "r", 5, 0), _bm(5, 5.0)),
        (TestCase("mid", ([0] * 100,), {}, "r", 100, 0), _bm(100, 0.5)),
    ]
    selected = AdaptiveTesting().select(samples, 2)
    assert [c.id for c in selected] == ["slow", "mid"]


def test_adaptive_select_respects_count():
    samples = [
        (TestCase(str(s), ([0] * s,), {}, "r", s, 0), _bm(s, 0.1))
        for s in (100, 500, 1000, 5000, 10000)
    ]
    selected = AdaptiveTesting().select(samples, 3)
    assert len(selected) == 3


def test_adaptive_select_empty():
    assert AdaptiveTesting().select([], 3) == []
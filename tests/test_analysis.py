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

def test_adaptive_mutate_keeps_size_and_changes_content():
    case = _case(100)
    mutated = AdaptiveTesting().mutate(case, seed=7)
    assert mutated.size == 100
    assert len(mutated.args[0]) == mutated.size
    assert mutated.args[0] != case.args[0]


def test_adaptive_mutate_size_matches_actual():
    for seed in range(5):
        case = _case(100)
        mutated = AdaptiveTesting().mutate(case, seed=seed)
        assert len(mutated.args[0]) == mutated.size == case.size


def test_adaptive_mutate_scalar_keeps_size():
    case = TestCase("t", (42,), {}, "scalar", 42, 0)
    mutated = AdaptiveTesting().mutate(case, seed=1)
    assert mutated.size == 42
    assert mutated.args[0] == 42


def test_adaptive_select_compares_same_size_only():
    samples = [
        (TestCase("tiny-slow", ([0] * 5,), {}, "r", 5, 0), _bm(5, 5.0)),
        (TestCase("large-fast", ([0] * 100,), {}, "r", 100, 0), _bm(100, 0.2)),
        (TestCase("large-slow", ([1] * 100,), {}, "r", 100, 0), _bm(100, 0.9)),
    ]
    selected = AdaptiveTesting().select(samples, 2)
    assert [c.id for c in selected] == ["large-slow", "large-fast"]
    assert all(c.size == 100 for c in selected)


def test_adaptive_select_respects_count():
    samples = [
        (TestCase(f"n{i}", ([i] * 50,), {}, "r", 50, i), _bm(50, 0.1 * (i + 1)))
        for i in range(5)
    ]
    selected = AdaptiveTesting().select(samples, 3)
    assert len(selected) == 3
    assert [c.size for c in selected] == [50, 50, 50]


def test_adaptive_select_empty():
    assert AdaptiveTesting().select([], 3) == []
    assert AdaptiveTesting().select([(_case(10), _bm(10, 0.1))], 0) == []


def test_adaptive_mutate_kwargs_and_short_lists():
    case = TestCase("kw", (), {"xs": [4, 3, 2, 1]}, "r", 4, 0)
    mutated = AdaptiveTesting().mutate(case, 11)
    assert mutated.size == 4
    assert len(mutated.kwargs["xs"]) == 4
    short = AdaptiveTesting().mutate(_case(1), 2)
    assert short.size == 1
    assert short.args[0] == [0]


def test_adaptive_iteration_keeps_slower_mutant(monkeypatch):
    from codearena.arena import _adaptive_iteration
    from codearena.common.models import RunConfig
    from codearena.core.solution import Solution
    from codearena.core.task import Task

    original = _case(8)
    original.id = "orig"
    start = _bm(8, 0.01)

    def fake_run(self, sol, case, config):
        slower = ":mut:" in case.id
        return BenchmarkResult(
            sol.id, case.size, case.category, 0.08 if slower else 0.01, 32, 1
        )

    monkeypatch.setattr("codearena.arena.Benchmark.run", fake_run)
    spec = Task("sorting", linear)
    sol = Solution("linear", "sorting", linear)
    worst = _adaptive_iteration(
        sol, spec, [(original, start)], RunConfig(timeout=1, repeats=1, sizes=(8,)), seed=3
    )
    assert worst is not None
    assert worst.size == 8
    assert ":mut:" in worst.id


def test_adaptive_iteration_keeps_original_if_mutant_not_slower(monkeypatch):
    from codearena.arena import _adaptive_iteration
    from codearena.common.enums import Status
    from codearena.common.models import RunConfig
    from codearena.core.solution import Solution
    from codearena.core.task import Task

    original = _case(8)
    original.id = "orig"
    calls = {"n": 0}

    def fake_run(self, sol, case, config):
        calls["n"] += 1
        if ":mut:" in case.id:
            return BenchmarkResult(sol.id, case.size, "adaptive", 0.001, 32, 1, status=Status.SUCCESS)
        return BenchmarkResult(sol.id, case.size, case.category, 0.05, 32, 1)

    monkeypatch.setattr("codearena.arena.Benchmark.run", fake_run)
    spec = Task("sorting", linear)
    sol = Solution("linear", "sorting", linear)
    worst = _adaptive_iteration(
        sol, spec, [(original, _bm(8, 0.05))], RunConfig(timeout=1, repeats=1, sizes=(8,)), seed=4
    )
    assert worst is original
    assert calls["n"] >= 1


def test_adaptive_iteration_ignores_failed_mutant(monkeypatch):
    from codearena.arena import _adaptive_iteration
    from codearena.common.enums import Status
    from codearena.common.models import RunConfig
    from codearena.core.solution import Solution
    from codearena.core.task import Task

    original = _case(8)
    original.id = "orig"

    def fake_run(self, sol, case, config):
        if ":mut:" in case.id:
            return BenchmarkResult(
                sol.id, case.size, "adaptive", float("inf"), 0, 1,
                status=Status.TIME_LIMIT_EXCEEDED, error="timeout",
            )
        return BenchmarkResult(sol.id, case.size, case.category, 0.02, 32, 1)

    monkeypatch.setattr("codearena.arena.Benchmark.run", fake_run)
    spec = Task("sorting", linear)
    sol = Solution("linear", "sorting", linear)
    worst = _adaptive_iteration(
        sol, spec, [(original, _bm(8, 0.02))], RunConfig(timeout=1, repeats=1, sizes=(8,)), seed=5
    )
    assert worst is original
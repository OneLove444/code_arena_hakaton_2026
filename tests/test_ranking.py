from __future__ import annotations

from codearena.ranking import PRESETS, apply_ranking, rank_solutions
from codearena.registry import ProfilePoint, RunResult, SolutionResult


def _sol(name, time, mem, eligible=True, passed=10, total=10):
    return SolutionResult(
        name=name,
        passed=passed,
        total=total,
        eligible=eligible,
        profile=[ProfilePoint(size=100, time_ms=time, memory_kb=mem)],
    )


def test_ineligible_not_ranked():
    sols = [
        _sol("fast", 1, 100),
        _sol("buggy", 0.1, 10, eligible=False, passed=7, total=10),
        _sol("slow", 50, 80),
    ]
    rank_solutions(sols, "speed")
    by = {s.name: s for s in sols}
    assert by["fast"].rank == 1
    assert by["slow"].rank == 2
    assert by["buggy"].rank is None


def test_memory_preset_prefers_small_footprint():
    sols = [
        _sol("tiny", 40, 10),
        _sol("huge", 5, 400),
    ]
    rank_solutions(sols, "memory")
    by = {s.name: s for s in sols}
    assert by["tiny"].rank == 1
    assert by["huge"].rank == 2


def test_apply_ranking_sorts():
    result = RunResult(
        task="t",
        sizes=[100],
        seed=1,
        timeout=1,
        repeats=1,
        solutions=[_sol("b", 8, 8), _sol("a", 1, 1)],
        weights=PRESETS["speed"],
    )
    apply_ranking(result, "speed")
    assert [s.name for s in result.solutions] == ["a", "b"]

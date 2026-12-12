from __future__ import annotations

from pathlib import Path

from codearena import Arena
from codearena.dashboard import render_html


def _ref(data: list[int]) -> list[int]:
    return sorted(data)


def _fast(data: list[int]) -> list[int]:
    return sorted(data)


def _slow(data: list[int]) -> list[int]:
    xs = list(data)
    for i in range(len(xs)):
        for j in range(0, len(xs) - i - 1):
            if xs[j] > xs[j + 1]:
                xs[j], xs[j + 1] = xs[j + 1], xs[j]
    return xs


def _buggy(data: list[int]) -> list[int]:
    return sorted(set(data))


def _hang(data: list[int]) -> list[int]:
    while True:
        pass


def test_full_contest(tmp_path):
    arena = Arena(storage_path=tmp_path / "h.db")
    arena.register_task(_ref, name="sorting")
    arena.register_solution(_fast, "sorting", name="fast")
    arena.register_solution(_slow, "sorting", name="slow")
    arena.register_solution(_buggy, "sorting", name="buggy")
    arena.register_solution(_hang, "sorting", name="hang")

    result = arena.run(
        task="sorting",
        sizes=[12, 24, 40],
        timeout=1.0,
        repeats=1,
        cases_per_size=1,
        seed=3,
        store=True,
        verbose=False,
    )
    by = {s.name: s for s in result.solutions}
    assert by["fast"].eligible and by["fast"].rank == 1
    assert by["slow"].eligible
    assert by["slow"].rank == 2
    assert not by["buggy"].eligible
    assert by["buggy"].counterexample is not None
    assert by["hang"].timeout
    assert by["hang"].rank is None
    assert by["fast"].complexity is not None or by["slow"].complexity is not None

    html = render_html(result)
    assert "fast" in html
    assert "CodeArena" in html
    path = arena.report(html=True, path=tmp_path / "r.html")
    assert path is not None and path.exists()


def test_discover(tmp_path):
    arena = Arena(storage_path=tmp_path / "h.db")
    arena.register_task(_ref, name="sorting")
    extra = Path(__file__).resolve().parents[1] / "examples" / "extra_solutions"
    found = arena.discover(extra)
    assert found >= 1
    names = [s.name for s in arena.solutions["sorting"]]
    assert "insertion_sort" in names


def _inplace_ref(data: list[int]) -> list[int]:
    data.sort()
    return data


def _identity(data: list[int]) -> list[int]:
    return data


def _mutates(data: list[int]) -> list[int]:
    data.sort()
    return data


def _reversed_gen(size, rng):
    return list(range(size, 0, -1))


def test_reference_does_not_mutate_solution_input(tmp_path):
    arena = Arena(storage_path=tmp_path / "h.db")
    arena.register_task(_inplace_ref, name="sorting", allow_mutation=False)
    arena.generator(task="sorting")(_reversed_gen)
    arena.register_solution(_identity, "sorting", name="identity")
    result = arena.run(
        task="sorting",
        sizes=[5],
        timeout=2.0,
        repeats=1,
        cases_per_size=1,
        seed=1,
        store=False,
        verbose=False,
    )
    by = {s.name: s for s in result.solutions}
    assert not by["identity"].eligible
    assert by["identity"].counterexample is not None
    expected = by["identity"].counterexample.expected
    actual = by["identity"].counterexample.actual
    assert expected != actual


def test_allow_mutation_is_passed_to_executor(tmp_path):
    forbidden = Arena(storage_path=tmp_path / "a.db")
    forbidden.register_task(_ref, name="sorting", allow_mutation=False)
    forbidden.generator(task="sorting")(_reversed_gen)
    forbidden.register_solution(_mutates, "sorting", name="inplace")
    blocked = forbidden.run(
        task="sorting",
        sizes=[6],
        timeout=2.0,
        repeats=1,
        cases_per_size=1,
        seed=2,
        store=False,
        verbose=False,
    )
    assert not blocked.solutions[0].eligible

    allowed = Arena(storage_path=tmp_path / "b.db")
    allowed.register_task(_ref, name="sorting", allow_mutation=True)
    allowed.generator(task="sorting")(_reversed_gen)
    allowed.register_solution(_mutates, "sorting", name="inplace")
    passed = allowed.run(
        task="sorting",
        sizes=[6],
        timeout=2.0,
        repeats=1,
        cases_per_size=1,
        seed=2,
        store=False,
        verbose=False,
    )
    assert passed.solutions[0].eligible


def test_run_builds_experiment_with_case_metadata(tmp_path):
    from codearena.common.models import Experiment
    from codearena.core.arena import Arena as CoreArena
    from codearena.core.schemas import Array, Integer

    assert CoreArena is Arena
    assert Integer(0, 4).validate(2)
    assert not Integer(0, 4).validate(9)
    assert Array(Integer(0, 2), 1, 3).validate([0, 1])
    assert not Array(Integer(0, 2), 1, 3).validate([])

    arena = Arena(storage_path=tmp_path / "h.db")
    arena.register_task(_ref, name="sorting")
    arena.register_solution(_fast, "sorting", name="fast")
    result = arena.run(
        task="sorting",
        sizes=[8, 16],
        timeout=2.0,
        repeats=1,
        cases_per_size=2,
        seed=4,
        store=False,
        verbose=False,
        adaptive=True,
    )
    experiment = arena.last_experiment
    assert isinstance(experiment, Experiment)
    assert experiment.task == "sorting"
    assert experiment.cases
    assert experiment.checks
    assert experiment.benchmarks
    for case in experiment.cases:
        assert case.id
        assert case.category
        assert case.size >= 0
        assert isinstance(case.seed, int)
    assert "experiment" in result.extra
    assert result.extra["experiment"]["task"] == "sorting"
    assert "fast" in experiment.worst_cases
    worst = experiment.worst_cases["fast"]
    assert worst.size == max(result.sizes)
    ranked_sizes = {point.size for sol in result.solutions if sol.eligible for point in sol.profile}
    assert ranked_sizes == set(result.sizes)


def _alternates(data):
    _alternates.calls = getattr(_alternates, "calls", 0) + 1
    return sorted(data) if _alternates.calls % 2 else []


def _fails_in_memory_profile(data):
    import tracemalloc
    if tracemalloc.is_tracing():
        raise ValueError("memory-phase failure")
    return sorted(data)


def _allocates(data):
    allocation = bytearray(512 * 1024**2)
    return sorted(data) if allocation else []


def _contest(tmp_path, func, **options):
    arena = Arena(storage_path=tmp_path / "arena.db")
    arena.register_task(_ref, name="sort", generator=_reversed_gen)
    arena.register_solution(func, "sort")
    run = arena.run(sizes=[4], repeats=2, cases_per_size=1, timeout=5, verbose=False, **options)
    return arena, run


def _flaky_ref(data: list[int]) -> list[int]:
    if len(data) == 16:
        raise ValueError("bad reference")
    return sorted(data)


def _wrong_on_16(data: list[int]) -> list[int]:
    if len(data) == 16:
        return []
    return sorted(data)


def test_broken_reference_invalidates_experiment(tmp_path):
    import pytest
    from codearena.common.exceptions import InvalidReferenceError

    arena = Arena(storage_path=tmp_path / "h.db")
    arena.register_task(_flaky_ref, name="sorting")
    arena.register_solution(_wrong_on_16, "sorting", name="wrong")
    with pytest.raises(InvalidReferenceError, match="Эксперимент некорректен"):
        arena.run(
            task="sorting",
            sizes=[16],
            timeout=2.0,
            repeats=1,
            cases_per_size=1,
            seed=1,
            store=True,
            verbose=False,
        )
    assert arena.last_result is None
    assert arena.storage.list_runs("sorting") == []


def test_partial_reference_failure_still_invalidates(tmp_path):
    import pytest
    from codearena.common.exceptions import InvalidReferenceError

    arena = Arena(storage_path=tmp_path / "h.db")
    arena.register_task(_flaky_ref, name="sorting")
    arena.register_solution(_wrong_on_16, "sorting", name="wrong")
    with pytest.raises(InvalidReferenceError, match="размер 16"):
        arena.run(
            task="sorting",
            sizes=[8, 16],
            timeout=2.0,
            repeats=1,
            cases_per_size=1,
            seed=2,
            store=True,
            verbose=False,
        )
    assert arena.storage.list_runs() == []


def test_invalid_reference_message_for_timeout_and_missing():
    from codearena.arena import _invalid_reference_message
    from codearena.common.enums import Status
    from codearena.common.models import ExecutionResult, TestCase
    from codearena.core.task import Task

    spec = Task("sorting", _ref)
    case = TestCase("sorting:1", ([1, 2],), {}, "random", 2, 0)
    assert "не вернул" in _invalid_reference_message(spec, [case], {})
    timed_out = ExecutionResult(case.id, "ref", Status.TIME_LIMIT_EXCEEDED, error="timeout")
    message = _invalid_reference_message(spec, [case], {case.id: timed_out})
    assert "TIME_LIMIT_EXCEEDED" in message
    assert "Эксперимент некорректен" in message
    ok = ExecutionResult(case.id, "ref", Status.SUCCESS, output=[1, 2])
    assert _invalid_reference_message(spec, [case], {case.id: ok}) is None
    assert _invalid_reference_message(Task("props", None), [case], {}) is None


def test_adaptive_off_does_not_record_worst_cases(tmp_path):
    arena = Arena(storage_path=tmp_path / "h.db")
    arena.register_task(_ref, name="sorting")
    arena.register_solution(_fast, "sorting", name="fast")
    arena.run(
        task="sorting",
        sizes=[8],
        timeout=2.0,
        repeats=1,
        cases_per_size=1,
        seed=4,
        store=False,
        verbose=False,
        adaptive=False,
    )
    assert arena.last_experiment.worst_cases == {}


def test_stability_and_profiling_errors_reach_every_report(tmp_path):
    from codearena.common.enums import Status
    from codearena.dashboard import render_console
    from codearena.reporting.adapter import as_run
    from codearena.storage import export_json, import_json

    for func, status in [(_alternates, Status.NON_DETERMINISTIC),
                         (_fails_in_memory_profile, Status.RUNTIME_ERROR)]:
        arena, run = _contest(tmp_path, func)
        assert not run.solutions[0].eligible and run.solutions[0].rank is None
        assert run.solutions[0].status == status
        assert arena.last_experiment.checks[-1].status == status
        assert as_run(arena.last_experiment).solutions[0].status == status
        assert arena.storage.load(run.extra["run_id"]).solutions[0].status == status
        assert import_json(export_json(run).encode()).solutions[0].status == status
        assert status.value in render_console(run) and status.value in render_html(run)


def test_contest_memory_limit(tmp_path):
    import sys
    import pytest
    from codearena.common.enums import Status

    if sys.platform != "linux":
        with pytest.raises(ValueError, match="Linux"):
            _contest(tmp_path, _allocates, memory_limit=256 * 1024**2)
        return
    arena, run = _contest(tmp_path, _allocates, memory_limit=256 * 1024**2)
    assert run.solutions[0].status == Status.MEMORY_LIMIT_EXCEEDED
    assert run.solutions[0].rank is None
    assert arena.last_experiment.checks[0].execution.status == Status.MEMORY_LIMIT_EXCEEDED

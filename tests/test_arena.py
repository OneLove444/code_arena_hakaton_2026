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

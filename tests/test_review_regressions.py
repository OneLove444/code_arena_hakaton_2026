import json
from pathlib import Path

import pytest

from codearena import Arena
from codearena.common.enums import Status
from codearena.complexity import estimate_complexity
from codearena.core.task import Task
from codearena.demo import mock_experiment
from codearena.registry import ProfilePoint
from codearena.reporting.adapter import as_run
from codearena.reporting.views import checks_by_category
from codearena.storage import export_json, import_json
from codearena.testing.checker import CorrectnessChecker
from codearena.testing.generator import TestGenerator as Generator


def sorting(data: list[int]):
    return sorted(data)


def integer(*, n: int):
    return n


def stall(data):
    while True:
        pass


def test_discover_to_ranking():
    arena = Arena()
    arena.register_task(sorting)
    folder = Path(__file__).resolve().parents[1] / "examples/extra_solutions"
    assert arena.discover(folder) == 1
    run = arena.run(sizes=[5], repeats=1, store=False, verbose=False)
    assert [(r.name, r.status, r.rank) for r in run.solutions] == [
        ("insertion_sort", Status.SUCCESS, 1)
    ]


def test_embedded_experiment_is_authoritative():
    run = as_run(mock_experiment())
    data = json.loads(export_json(run))
    row = next(r for r in data["solutions"] if r["eligible"])
    original_time = row["profile"][0]["time_ms"]
    row["profile"][0]["time_ms"] = 0
    restored = import_json(json.dumps(data).encode())
    assert next(r for r in restored.solutions if r.name == row["name"]).profile[0].time_ms == original_time
    data["solutions"].append(dict(row, name="not measured"))
    with pytest.raises(ValueError, match="Solution names"):
        import_json(json.dumps(data).encode())


def test_integer_size_and_complexity():
    gen = Generator(Task("integer", integer))
    for n in (10, 100, 1000):
        case = gen.generate(n)
        assert case.kwargs == {"n": n} and case.size == n
    assert estimate_complexity([ProfilePoint(10, 5, 0)] * 3) == (None, {})


def test_registered_extensions_are_used():
    arena = Arena()
    task = arena.register_task(sorting)
    arena.register_solution(sorting, task.name)
    observed = []

    class Checker(CorrectnessChecker):
        def check(self, case, result, reference):
            observed.append(case.args)
            return super().check(case, result, reference)

    class Reporter:
        def render(self, experiment):
            return experiment.task

    arena.register_checker("mycheck", Checker(task))
    arena.register_reporter("brief", Reporter())
    arena.generator(name="fixed")(lambda size, rng: [2, 1])
    metric_inputs = []
    @arena.metric(name="length")
    def length(execution):
        metric_inputs.append(execution.output)
        return len(execution.output)

    kwargs = dict(sizes=[2], cases_per_size=1, repeats=1, store=False, verbose=False,
                  generator="fixed", checker="mycheck")
    row = arena.run(**kwargs, weights={"length": 1}).solutions[0]
    assert row.rank == 1 and observed == [([2, 1],)] and metric_inputs == [[1, 2]]
    assert arena.report(format="brief") == "sorting"
    with pytest.raises(ValueError, match="Unknown ranking metric"):
        arena.run(**kwargs, weights={"missing": 1})


def test_timeout_skips_following_cases():
    arena = Arena()
    arena.register_task(sorting, generator=lambda size, rng: [2, 1])
    arena.register_solution(stall, "sorting")
    arena.run(sizes=[2], cases_per_size=2, repeats=1, timeout=1, store=False, verbose=False)
    exp = arena.last_experiment
    assert [c.status for c in exp.checks] == [Status.TIME_LIMIT_EXCEEDED, Status.SKIPPED]
    assert "пропущено 1" in checks_by_category(exp)["random"]["stall"]

"""Issue #14: regressions through the public Arena and legacy generator."""
import random

from codearena import Arena
from codearena.common.enums import Status
from codearena.dashboard import render_html
from codearena.core.schemas import Array, Integer
from codearena.generator import generate_cases
from codearena.registry import Task
from codearena.shrinker import shrink_counterexample
from codearena.testing.shrinker import Shrinker
from codearena.reporting.adapter import as_run, schema
from codearena.testing.generator import TestGenerator


def inplace_reference(data: list[int]) -> list[int]:
    data.sort()
    return data


def identity(data: list[int]) -> list[int]:
    return data


def correct(data: list[int]) -> list[int]:
    return sorted(data)


def loses_duplicates(data: list[int]) -> list[int]:
    return sorted(set(data))


def descending(size, rng):
    return list(range(size, 0, -1))


def duplicate_payload(size, rng):
    return [rng.randint(2, 9)] * max(2, size)


def run_options(**overrides):
    return dict(dict(sizes=[8], seed=42, cases_per_size=1, repeats=1,
                     timeout=3.0, store=False, verbose=False), **overrides)


def test_legacy_generator_preserves_inputs():
    task = Task(name="sorting", func=inplace_reference, generator=descending)
    case = generate_cases(task, [8], cases_per_size=1, include_edges=False)[0]
    assert case.args[0] == list(range(8, 0, -1))
    assert case.expected == list(range(1, 9))


def test_legacy_shrinker_recomputes_mutating_reference():
    data = [5, 4, 3, 2, 1]
    cx = shrink_counterexample(solution=identity, reference=inplace_reference,
                               args=(data,), kwargs={}, expected=sorted(data),
                               actual=data[:], error=None, original_size=len(data))
    assert data == [5, 4, 3, 2, 1]
    assert cx.expected == sorted(cx.args[0])
    assert cx.actual == cx.args[0]
    assert cx.expected != cx.actual


def test_public_run_mutating_reference(tmp_path):
    arena = Arena(storage_path=tmp_path / "history.db")
    arena.register_task(inplace_reference, name="sorting", generator=descending)
    arena.register_solution(identity, "sorting")
    arena.register_solution(correct, "sorting")
    run = arena.run(task="sorting", **run_options())
    by_name = {s.name: s for s in run.solutions}
    assert not by_name["identity"].eligible
    assert by_name["identity"].status == Status.WRONG_ANSWER
    assert by_name["correct"].eligible
    exp = arena.last_experiment
    assert exp.cases[0].args[0] == list(range(8, 0, -1))
    assert exp.counterexample_checks["identity"].status == Status.WRONG_ANSWER


def test_public_run_allowed_mutation_remains_ranked(tmp_path):
    arena = Arena(storage_path=tmp_path / "history.db")
    arena.register_task(correct, name="sorting", generator=descending, allow_mutation=True)
    arena.register_solution(inplace_reference, "sorting")
    result = arena.run(task="sorting", **run_options())
    assert result.solutions[0].eligible
    assert result.solutions[0].profile


def test_public_run_shrink_and_serialized_report(tmp_path):
    arena = Arena(storage_path=tmp_path / "history.db")
    arena.register_task(correct, name="sorting", generator=duplicate_payload,
                        input_schema=Array(Integer(2, 9), 2, 100))
    arena.register_solution(loses_duplicates, "sorting")
    run = arena.run(task="sorting", **run_options(sizes=[32]))
    exp = arena.last_experiment
    case = exp.counterexamples["loses_duplicates"]
    evidence = exp.counterexample_checks["loses_duplicates"]
    original = exp.cases[0]
    assert 2 <= case.size < original.size
    assert arena.tasks["sorting"].input_schema.validate(case.args[0])
    assert (case.id, case.seed, case.category) == (original.id, original.seed, original.category)
    assert evidence.status == Status.WRONG_ANSWER
    assert evidence.expected == sorted(case.args[0])
    assert evidence.execution.output == sorted(set(case.args[0]))
    assert len(exp.checks[0].expected) == original.size
    # Both the old public report and the JSON Experiment adapter agree.
    decoded = schema.validate_json(schema.dump_json(exp))
    for result in (run, as_run(decoded)):
        cx = result.solutions[0].counterexample
        assert cx.minimized and cx.original_size == original.size
        assert cx.expected == sorted(cx.args[0])
        assert cx.actual == sorted(set(cx.args[0]))
        assert "Получено" in cx.format()
        html = render_html(result)
        assert str(cx.expected) in html and str(cx.actual) in html
    # Old JSON without fresh evidence must never report mismatched outputs.
    decoded.counterexample_checks.clear()
    assert as_run(decoded).solutions[0].counterexample is None


def test_public_run_rejects_non_reproducing_shrink(tmp_path, monkeypatch):
    from dataclasses import replace

    def invalid_shrink(self, case, fails):
        return replace(case, args=([2],), size=1)

    monkeypatch.setattr(Shrinker, "shrink", invalid_shrink)
    arena = Arena(storage_path=tmp_path / "history.db")
    arena.register_task(correct, name="sorting", generator=duplicate_payload)
    arena.register_solution(loses_duplicates, "sorting")
    run = arena.run(task="sorting", **run_options())
    cx = run.solutions[0].counterexample
    assert not cx.minimized
    assert cx.args == arena.last_experiment.cases[0].args
    assert cx.expected == sorted(cx.args[0])
    assert cx.actual == sorted(set(cx.args[0]))


def test_public_run_metadata_and_seed(tmp_path):
    arena = Arena(storage_path=tmp_path / "history.db")
    arena.register_task(correct, name="sorting")
    arena.register_solution(correct, "sorting")
    first = arena.run(task="sorting", **run_options(sizes=[5, 9], cases_per_size=2))
    exp = arena.last_experiment
    generator = TestGenerator(arena.tasks["sorting"], seed=42)
    assert exp.cases[:4] == [generator.generate(n) for n in (5, 5, 9, 9)]
    assert {c.category for c in exp.cases} >= {"random", "sorted", "duplicates", "boundary"}
    assert len({c.id for c in exp.cases}) == len(exp.cases)
    ids = {c.id for c in exp.cases}
    assert all(c.execution.test_id in ids for c in exp.checks)
    by_id = {c.id: c for c in exp.benchmark_cases}
    assert len(by_id) == 2
    for b in exp.benchmarks:
        c = by_id[b.test_id]
        assert (b.size, b.category, b.seed) == (c.size, c.category, c.seed)
        assert b.category == "random"
    second = arena.run(task="sorting", **run_options(sizes=[5, 9], cases_per_size=2))
    assert first.extra["experiment"]["cases"] == second.extra["experiment"]["cases"]


def test_custom_generator_case_seed_and_size(tmp_path):
    arena = Arena(storage_path=tmp_path / "history.db")
    arena.register_task(correct, name="sorting", generator=duplicate_payload)
    arena.register_solution(loses_duplicates, "sorting")
    arena.run(task="sorting", **run_options(sizes=[1, 3], cases_per_size=2))
    cases = arena.last_experiment.cases
    assert len({c.seed for c in cases}) == len(cases)
    for case, requested in zip(cases, (1, 1, 3, 3)):
        assert case.args[0] == duplicate_payload(requested, random.Random(case.seed))
        assert case.size == len(case.args[0])

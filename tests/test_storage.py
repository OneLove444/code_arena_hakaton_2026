from __future__ import annotations

from codearena.ranking import apply_ranking
from codearena.registry import ProfilePoint, RunResult, SolutionResult
from codearena.storage import Storage, diff_runs


def _run(task="t", time=1.0, name="s"):
    sol = SolutionResult(
        name=name,
        passed=3,
        total=3,
        eligible=True,
        profile=[ProfilePoint(size=10, time_ms=time, memory_kb=4)],
    )
    result = RunResult(
        task=task,
        sizes=[10],
        seed=1,
        timeout=1,
        repeats=1,
        solutions=[sol],
        weights={"time": 1.0, "memory": 0.0},
    )
    return apply_ranking(result)


def test_save_load_roundtrip(tmp_path):
    store = Storage(tmp_path / "h.db")
    run_id = store.save(_run())
    loaded = store.load(run_id)
    assert loaded.task == "t"
    assert loaded.solutions[0].name == "s"
    assert loaded.solutions[0].eligible
    listed = store.list_runs("t")
    assert listed[0]["id"] == run_id


def test_compare_runs(tmp_path):
    store = Storage(tmp_path / "h.db")
    a = store.save(_run(time=10.0))
    b = store.save(_run(time=1.0))
    diff = store.compare(a, b)
    assert diff["rows"][0]["left_time_ms"] == 10.0
    assert diff["rows"][0]["right_time_ms"] == 1.0
    assert diff_runs(store.load(a), store.load(b))["rows"]

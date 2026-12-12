import json
import re
from io import BytesIO

import pytest

from codearena.ranking import apply_ranking
from codearena.registry import ProfilePoint, RunResult, SolutionResult
from codearena.reporting.web import create_app
from codearena.storage import Storage, export_json, import_json


def sample():
    solutions = [
        SolutionResult(
            name,
            2,
            2,
            eligible=True,
            profile=[ProfilePoint(100, time, memory), ProfilePoint(10, small, 1)],
        )
        for name, time, memory, small in [
            ("fast", 1, 50, 0.5),
            ("tiny", 3, 2, 0.2),
            ("missing", float("inf"), 5, 0.1),
        ]
    ]
    return apply_ranking(RunResult("<script>", [100, 10], 42, 2, 3, solutions, {}), "speed")


def test_export_import():
    raw = export_json(sample())
    assert "Infinity" not in raw
    restored = import_json(raw.encode())
    assert [s.name for s in restored.solutions] == ["fast", "tiny", "missing"]
    assert restored.solutions[-1].profile[0].time_ms == float("inf")


def test_roundtrip(tmp_path):
    path = tmp_path / "db"
    app = create_app(path)
    client = app.test_client()
    home = client.get("/").text
    assert "Первый эксперимент" in home
    assert 'id="ny-countdown"' in home
    assert "до Нового года" in home
    response = client.post(
        "/import", data={"report": (BytesIO(export_json(sample()).encode()), "sample.json")}
    )
    assert response.status_code == 303
    link = response.location + "&speed=0"
    report = client.get(link + "&download=html").text
    assert "&lt;script&gt;" in report
    assert "<h1><script>" not in report
    assert 'id="ny-countdown"' in report
    assert report.count("data:image/png;base64,") == 2
    data = client.get(link + "&download=json").json
    assert data["solutions"][0]["name"] == "tiny"
    assert Storage(path).load(1).solutions[0].name == "fast"
    assert client.get("/?run=1&speed=-1").status_code == 400


@pytest.mark.parametrize("data", [{}, None, {"task": "a", "solutions": [{"name": "b"}]}])
def test_bad_files(tmp_path, data):
    path = tmp_path / "db"
    client = create_app(path).test_client()
    response = client.post(
        "/import", data={"report": (BytesIO(json.dumps(data).encode()), "bad.json")}
    )
    assert response.status_code == 400
    assert not Storage(path).list_runs()


def test_experiment_contract(tmp_path):
    from codearena.demo import mock_experiment
    from codearena.reporting.dashboard import Dashboard, JsonReporter
    from codearena.reporting.pareto import ParetoAnalyzer
    from codearena.reporting.storage import SQLiteStorage

    experiment = mock_experiment()
    store = SQLiteStorage(tmp_path / "db")
    store.save(experiment)
    assert store.history("sorting") == [experiment]
    assert store.load(experiment.id) == experiment
    assert "Broken Sort" in Dashboard().render(experiment)
    result = import_json(JsonReporter().render(experiment).encode())
    point = next(s for s in result.solutions if s.name == "Merge Sort").profile[0]
    assert point.time_ms == 4
    assert point.memory_kb == 128
    assert ParetoAnalyzer().front(experiment, 1000, "random") == {
        "Merge Sort",
        "Quick Sort",
        "Bubble Sort",
    }


class MemoryStorage:
    def __init__(self):
        self.runs = {}

    def save(self, result):
        key = len(self.runs) + 1
        self.runs[key] = result
        return key

    def load(self, run_id):
        return self.runs[run_id]

    def list_runs(self, task=None, limit=20):
        rows = [
            dict(id=i, task_name=r.task, timestamp=r.timestamp, seed=r.seed)
            for i, r in reversed(self.runs.items())
            if task is None or r.task == task
        ]
        return rows if limit == -1 else rows[:limit]


def test_uploaded_reference_with_injected_storage(tmp_path):
    from codearena import Arena
    from codearena.demo import mock_experiment
    from codearena.reporting.storage import ExperimentStorage

    store = MemoryStorage()
    db = tmp_path / "unused.db"
    assert Arena(db, storage=store).storage is store
    client = create_app(db, storage=store, trusted_uploads=True).test_client()
    token = re.search('name="token" value="([^"]+)"', client.get("/new").text)[1]
    form = dict(
        task="sorting",
        sizes="20, 10",
        cases="1",
        repeats="1",
        timeout="3",
        seed="23",
        speed="80",
        token=token,
        source="invalid source",
        adaptive="on",
        candidate="def broken(data: list[int]): return []",
    )
    form["reference"] = (BytesIO(b"def ref(data: list[int]): return sorted(data)"), "ref.py")
    form["solutions"] = (
        BytesIO(b"def sort_copy(data: list[int]): return sorted(data)"),
        "solution.py",
    )
    response = client.post("/new", data=form)
    assert response.status_code == 303, response.text
    result = store.load(1)
    from codearena.reporting.views import experiment_of

    saved = experiment_of(result)
    assert saved.benchmark_cases
    html = client.get("/?run=1&download=html").text
    assert "Самые медленные входы" in html and "Оптимальны по Парето" in html
    assert "sort_copy" in result.extra["experiment"]["worst_cases"]
    assert result.sizes == [10, 20] and result.seed == 23
    assert [(s.name, s.eligible) for s in result.solutions] == [
        ("sort_copy", True),
        ("broken", False),
    ]
    assert client.get("/?run=1&speed=0&download=json").json["weights"]["memory"] == 1
    assert result.weights["time"] == 0.8
    experiments = ExperimentStorage(store)
    experiments.save(mock_experiment())
    history = experiments.history("sorting")
    assert mock_experiment() in history
    assert history[0] == mock_experiment()
    assert not db.exists()


def test_local_upload_only(tmp_path):
    client = create_app(tmp_path / "db").test_client()
    assert client.post("/new").status_code == 403
    assert client.get("/new", environ_overrides={"REMOTE_ADDR": "192.0.2.1"}).status_code == 403


def test_manual_check_keeps_selected_report():
    store = MemoryStorage()
    first = sample()
    first.task = "first"
    store.save(first)
    store.save(sample())
    client = create_app(storage=store, trusted_uploads=True).test_client()
    page = client.get("/?run=1&speed=25").text
    assert 'action="/execute?run=1&amp;speed=25"' in page
    token = re.search('name="token" value="([^"]+)"', page)[1]
    result = client.post("/execute?run=1&speed=25", data={"token": token})
    assert result.status_code == 400
    assert "<h1>first</h1>" in result.text
    assert 'name="speed" value="25"' in result.text
    assert len(store.runs) == 2


def test_inline_solution_limit(tmp_path):
    client = create_app(tmp_path / "db", trusted_uploads=True).test_client()
    token = re.search('name="token" value="([^"]+)"', client.get("/new").text)[1]
    form = dict(
        task="sorting",
        sizes="5",
        cases="1",
        repeats="1",
        timeout="3",
        seed="23",
        speed="80",
        token=token,
        source="def ref(data: list[int]): return sorted(data)",
    )
    form["candidate"] = "\n".join(f"def f{i}(data: list[int]): return data" for i in range(13))
    response = client.post("/new", data=form)
    assert response.status_code == 400 and "до 12 решений суммарно" in response.text
    form["candidate"] = "def solve(data): pass\ndef solve(data): pass"
    assert "объявлена дважды" in client.post("/new", data=form).text


def test_failed_measurement_cannot_win_memory_ranking(tmp_path):
    from codearena.common.enums import Status
    from codearena.demo import mock_experiment
    from codearena.reporting.dashboard import JsonReporter
    from codearena.reporting.pareto import frontier
    from codearena.reporting.storage import ExperimentStorage

    exp = mock_experiment()
    failed = exp.benchmarks[0]
    failed.status = Status.TIME_LIMIT_EXCEEDED
    failed.median_time = float("inf")
    failed.peak_memory = 0
    failed.repeats = 0
    raw = json.loads(JsonReporter().render(exp))
    raw["benchmarks"][1]["peak_memory"] = float(raw["benchmarks"][1]["peak_memory"])
    run = import_json(json.dumps(raw).encode())
    db = Storage(tmp_path / "history.db")
    loaded = db.load(db.save(import_json(export_json(run).encode())))
    assert ExperimentStorage(db).load(exp.id).benchmarks[0].status == failed.status
    apply_ranking(loaded, "memory")
    row = next(s for s in loaded.solutions if s.name == failed.solution_id)
    assert row.rank is None and row.timeout
    assert row.name not in frontier(loaded)
    assert loaded.solutions[0].name == "Bubble Sort"
    legacy = apply_ranking(sample(), "memory")
    assert next(s for s in legacy.solutions if s.name == "missing").rank is None


def test_categories_and_comparison(tmp_path):
    from dataclasses import replace

    from codearena.demo import mock_experiment
    from codearena.reporting.adapter import as_run

    exp = mock_experiment()
    exp.benchmark_cases = [
        replace(exp.cases[0], category=c, size=1000, id=c) for c in ("random", "sorted")
    ]
    exp.benchmarks += [
        replace(b, category="sorted", median_time=b.median_time * 2) for b in exp.benchmarks
    ]
    run = as_run(exp)
    assert len(run.solutions) == 6
    assert next(s for s in run.solutions if s.name == "Merge Sort").profile[0].time_ms == 6
    store = Storage(tmp_path / "runs.db")
    store.save(run)
    exp.benchmarks[3].median_time *= 1.25
    store.save(as_run(exp))
    client = create_app(storage=store).test_client()
    link = "/?run=2&category=sorted&baseline=1"
    page = client.get(link).text
    assert "+25.0%" in page and "Оптимальны по Парето" in page
    assert "Проверки по категориям" in page
    data = client.get(link + "&download=json").json
    assert (
        next(s for s in data["solutions"] if s["name"] == "Merge Sort")["profile"][0]["time_ms"]
        == 10
    )
    exp.benchmark_cases[0].seed += 1
    store.save(as_run(exp))
    assert "Сравнение недоступно" in client.get("/?run=3&baseline=1").text

def test_import_excludes_incomplete_profile():
    from codearena.reporting.pareto import frontier
    from codearena.reporting.dashboard import explain_run

    run = sample()
    fast = next(s for s in run.solutions if s.name == "fast")

    fast.profile = [
        ProfilePoint(10, 0.0001, 0)
    ]

    restored = import_json(export_json(run).encode())

    fast = next(
        s for s in restored.solutions
        if s.name == "fast"
    )

    assert not fast.eligible
    assert fast.rank is None
    assert "fast" not in frontier(restored)
    assert all(
        "fast" not in text
        for text in explain_run(restored)
    )
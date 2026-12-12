"""SQLite history of competition runs."""

from __future__ import annotations

import json
import math
import sqlite3
from pathlib import Path
from typing import Any, Protocol, TypedDict

from pydantic import TypeAdapter

from .common.enums import Status
from .ranking import (
    apply_ranking,
    check_measurements,
    expected_sizes,
)
from .registry import (
    CounterExample,
    ProfilePoint,
    RunResult,
    SolutionResult,
    to_jsonable,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_name TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    seed INTEGER,
    config_json TEXT NOT NULL,
    results_json TEXT NOT NULL
);
"""


class RunInfo(TypedDict):
    id: int
    task_name: str
    timestamp: str
    seed: int


class RunStorage(Protocol):
    """Run IDs are positive. History is newest first, limit=-1 returns all runs."""

    def save(self, result: RunResult) -> int: ...
    def load(self, run_id: int) -> RunResult: ...
    def list_runs(self, task: str | None = None, limit: int = 20) -> list[RunInfo]: ...


class SQLiteStorage:
    def __init__(self, path: str | Path = ".arena/history.db") -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def save(self, result: RunResult) -> int:
        payload = to_jsonable(result)
        config = {
            "sizes": result.sizes,
            "seed": result.seed,
            "timeout": result.timeout,
            "repeats": result.repeats,
            "weights": result.weights,
        }
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO runs (task_name, timestamp, seed, config_json, results_json) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    result.task,
                    result.timestamp,
                    result.seed,
                    json.dumps(config, ensure_ascii=False),
                    json.dumps(payload, ensure_ascii=False),
                ),
            )
            conn.commit()
            return int(cur.lastrowid)

    def list_runs(self, task: str | None = None, limit: int = 20) -> list[RunInfo]:
        sql = "SELECT id, task_name, timestamp, seed FROM runs"
        params: tuple = ()
        if task:
            sql += " WHERE task_name = ?"
            params = (task,)
        sql += " ORDER BY id DESC LIMIT ?"
        params = params + (limit,)
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [RunInfo(**dict(r)) for r in rows]

    def load(self, run_id: int) -> RunResult:
        with self._connect() as conn:
            row = conn.execute("SELECT results_json FROM runs WHERE id = ?", (run_id,)).fetchone()
        if row is None:
            raise KeyError(f"run {run_id} not found")
        return run_result_from_dict(json.loads(row["results_json"]))

    def compare(self, left_id: int, right_id: int) -> dict[str, Any]:
        left = self.load(left_id)
        right = self.load(right_id)
        return diff_runs(left, right)


Storage = SQLiteStorage


def run_result_from_dict(data: dict[str, Any]) -> RunResult:
    solutions = []
    for item in data.get("solutions", []):
        cx = item.get("counterexample")
        counter = None
        if cx:
            counter = CounterExample(
                args=tuple(cx.get("args") or ()),
                kwargs=cx.get("kwargs") or {},
                expected=cx.get("expected"),
                actual=cx.get("actual"),
                error=cx.get("error"),
                original_size=cx.get("original_size") or 0,
                minimized=bool(cx.get("minimized")),
            )
        profile = [
            ProfilePoint(size=p["size"], time_ms=p["time_ms"], memory_kb=p["memory_kb"])
            for p in item.get("profile", [])
        ]
        solutions.append(
            SolutionResult(
                name=item["name"],
                passed=item.get("passed", 0),
                total=item.get("total", 0),
                timeout=item.get("timeout", False),
                crashed=item.get("crashed", False),
                status=Status(item["status"]) if item.get("status") else None,
                error=item.get("error"),
                counterexample=counter,
                profile=profile,
                complexity=item.get("complexity"),
                complexity_scores=item.get("complexity_scores") or {},
                rank=item.get("rank"),
                score=item.get("score"),
                eligible=item.get("eligible", False),
                hotspots=item.get("hotspots"),
            )
        )
    result = RunResult(
        task=data["task"],
        sizes=list(data.get("sizes") or []),
        seed=int(data.get("seed") or 0),
        timeout=float(data.get("timeout") or 0),
        repeats=int(data.get("repeats") or 1),
        solutions=solutions,
        weights=data.get("weights") or {},
        timestamp=data.get("timestamp") or "",
        extra=data.get("extra") or {},
    )
    for row in result.solutions:
        check_measurements(row, expected_sizes(result))

    if set(result.weights) <= {"time", "memory"}:
        return apply_ranking(
            result,
            result.weights or "default",
        )

    return result


def diff_runs(left: RunResult, right: RunResult) -> dict[str, Any]:
    left_map = {s.name: s for s in left.solutions}
    right_map = {s.name: s for s in right.solutions}
    names = sorted(set(left_map) | set(right_map))
    rows = []
    for name in names:
        a, b = left_map.get(name), right_map.get(name)
        rows.append(
            {
                "name": name,
                "left_rank": None if a is None else a.rank,
                "right_rank": None if b is None else b.rank,
                "left_time_ms": None if a is None else a.median_time_ms,
                "right_time_ms": None if b is None else b.median_time_ms,
                "left_memory_kb": None if a is None else a.peak_memory_kb,
                "right_memory_kb": None if b is None else b.peak_memory_kb,
                "left_tests": None if a is None else a.tests_label,
                "right_tests": None if b is None else b.tests_label,
            }
        )
    return {
        "left": {"task": left.task, "timestamp": left.timestamp},
        "right": {"task": right.task, "timestamp": right.timestamp},
        "rows": rows,
    }


run_schema = TypeAdapter(RunResult)


def export_json(result: RunResult) -> str:
    """JSON null denotes an unavailable measurement."""
    return run_schema.dump_json(result, indent=2, fallback=repr).decode()


def import_json(raw: bytes) -> RunResult:
    from .reporting.adapter import as_run, read_experiment

    data = json.loads(raw)
    if "config" in data and "id" in data:
        experiment = read_experiment(data)
        data = json.loads(export_json(as_run(experiment)))
    for solution in data["solutions"]:
        for point in solution.get("profile", []):
            for key in ("time_ms", "memory_kb"):
                if point[key] is None:
                    point[key] = math.inf
        scores = solution.get("complexity_scores", {})
        for key, value in scores.items():
            if value is None:
                scores[key] = math.inf
    result = run_schema.validate_json(json.dumps(data), strict=True)
    if "experiment" in result.extra:
        experiment = read_experiment(result.extra["experiment"])
        if experiment.task != result.task:
            raise ValueError("Inconsistent experiment task")
        category = result.extra.get("category", "")

        verified = {
            s.name: s
            for s in as_run(experiment, category).solutions
        }
        if set(verified) != {row.name for row in result.solutions}:
            raise ValueError("Solution names disagree with the embedded experiment")
        for row in result.solutions:
            original = verified[row.name]
            row.profile = original.profile
            row.passed, row.total = original.passed, original.total
            if not original.eligible:
                row.eligible = False
                row.status = original.status
                row.error = original.error or row.error
    if not -(2**63) <= result.seed < 2**63:
        raise ValueError("Invalid seed")
    names = {s.name.strip() for s in result.solutions}
    if not result.task.strip() or not names or "" in names or len(names) != len(result.solutions):
        raise ValueError("Invalid names")
    if result.repeats < 1 or not 0 < result.timeout < math.inf or any(n < 0 for n in result.sizes):
        raise ValueError("Invalid configuration")
    if any(not 0 <= w < math.inf for w in result.weights.values()):
        raise ValueError("Invalid weights")
    for s in result.solutions:
        if not 0 <= s.passed <= s.total:
            raise ValueError("Invalid test counts")
        check_measurements(s, expected_sizes(result))
        for p in s.profile:
            if p.size < 0 or not (p.time_ms >= 0 and p.memory_kb >= 0):
                raise ValueError("Invalid measurement")
    result.extra.pop("run_id", None)
    if set(result.weights) <= {"time", "memory"}:
        return apply_ranking(result, result.weights if sum(result.weights.values()) else "default")
    return result

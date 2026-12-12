"""Isolated execution of untrusted-but-local solution callables."""

from __future__ import annotations

import math
import multiprocessing as mp
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable


@dataclass
class ExecutionResult:
    status: str  # ok | error | timeout
    value: Any = None
    error: str | None = None
    traceback: str | None = None
    elapsed_s: float | None = None
    peak_memory_bytes: int | None = None

    @property
    def ok(self) -> bool:
        return self.status == "ok"

    @property
    def timed_out(self) -> bool:
        return self.status == "timeout"


def values_equal(left: Any, right: Any, rel_tol: float = 1e-9, abs_tol: float = 1e-9) -> bool:
    """Structural equality with float tolerance."""
    if left is right:
        return True
    if isinstance(left, float) or isinstance(right, float):
        try:
            return math.isclose(float(left), float(right), rel_tol=rel_tol, abs_tol=abs_tol)
        except (TypeError, ValueError):
            return False
    if isinstance(left, (list, tuple)) and isinstance(right, (list, tuple)):
        if len(left) != len(right):
            return False
        return all(values_equal(a, b, rel_tol, abs_tol) for a, b in zip(left, right))
    if isinstance(left, dict) and isinstance(right, dict):
        if left.keys() != right.keys():
            return False
        return all(values_equal(left[k], right[k], rel_tol, abs_tol) for k in left)
    try:
        return bool(left == right)
    except Exception:
        return False


def _worker(func: Callable, in_q: mp.Queue, out_q: mp.Queue, ready: Any) -> None:
    """Long-lived worker: pull jobs, run them, push results.

    A hung call is killed by the parent via Process.terminate.
    """
    import time
    import tracemalloc

    ready.set()
    while True:
        job = in_q.get()
        if job is None:
            break
        job_id, args, kwargs, measure_memory = job
        try:
            if measure_memory:
                tracemalloc.start()
            t0 = time.perf_counter()
            value = func(*args, **kwargs)
            elapsed = time.perf_counter() - t0
            peak = 0
            if measure_memory:
                _, peak = tracemalloc.get_traced_memory()
                tracemalloc.stop()
            out_q.put(
                {
                    "id": job_id,
                    "status": "ok",
                    "value": value,
                    "elapsed_s": elapsed,
                    "peak_memory_bytes": int(peak),
                }
            )
        except Exception as exc:
            try:
                if measure_memory:
                    tracemalloc.stop()
            except Exception:
                pass
            out_q.put(
                {
                    "id": job_id,
                    "status": "error",
                    "error": repr(exc),
                    "traceback": traceback.format_exc(),
                    "elapsed_s": None,
                    "peak_memory_bytes": None,
                }
            )


def _ctx() -> mp.context.BaseContext:
    # spawn is the safe default on Windows and avoids forking a dirty interpreter
    return mp.get_context("spawn")


class IsolatedSession:
    """One subprocess bound to a single callable.

    If the callable hangs, the process is terminated and a fresh one is started
    so later cases can still run.
    """

    def __init__(self, func: Callable, timeout: float = 5.0) -> None:
        self.func = func
        self.timeout = timeout
        self._ctx = _ctx()
        self._proc: mp.Process | None = None
        self._in: mp.Queue | None = None
        self._out: mp.Queue | None = None
        self._job_id = 0
        self._start()

    def _start(self) -> None:
        self._close_queues()
        self._in = self._ctx.Queue()
        self._out = self._ctx.Queue()
        ready = self._ctx.Event()
        self._proc = self._ctx.Process(
            target=_worker,
            args=(self.func, self._in, self._out, ready),
            daemon=True,
        )
        self._proc.start()
        if not ready.wait(timeout=15):
            self._kill()
            raise RuntimeError("failed to start isolated worker process")

    def _close_queues(self) -> None:
        for q in (self._in, self._out):
            if q is None:
                continue
            try:
                q.close()
            except Exception:
                pass
            try:
                q.cancel_join_thread()
            except Exception:
                pass
        self._in = None
        self._out = None

    def _kill(self) -> None:
        proc = self._proc
        if proc is not None and proc.is_alive():
            proc.terminate()
            proc.join(timeout=1.0)
            if proc.is_alive():
                proc.kill()
                proc.join(timeout=1.0)
        if proc is not None:
            proc.close()
        self._proc = None
        self._close_queues()

    def run(
        self,
        args: tuple = (),
        kwargs: dict | None = None,
        *,
        timeout: float | None = None,
        measure_memory: bool = False,
    ) -> ExecutionResult:
        if self._proc is None or not self._proc.is_alive():
            self._start()
        assert self._in is not None and self._out is not None
        kwargs = kwargs or {}
        self._job_id += 1
        job_id = self._job_id
        self._in.put((job_id, args, kwargs, measure_memory))
        wait = self.timeout if timeout is None else timeout
        try:
            payload = self._out.get(timeout=wait)
        except Exception:
            self._kill()
            self._start()
            return ExecutionResult(status="timeout", error=f"timeout after {wait}s")
        if payload.get("id") != job_id:
            return ExecutionResult(status="error", error="out-of-order worker reply")
        if payload["status"] == "ok":
            return ExecutionResult(
                status="ok",
                value=payload.get("value"),
                elapsed_s=payload.get("elapsed_s"),
                peak_memory_bytes=payload.get("peak_memory_bytes"),
            )
        return ExecutionResult(
            status="error",
            error=payload.get("error"),
            traceback=payload.get("traceback"),
            elapsed_s=payload.get("elapsed_s"),
        )

    def close(self) -> None:
        if self._in is not None and self._proc is not None and self._proc.is_alive():
            try:
                self._in.put(None)
            except Exception:
                pass
        self._kill()

    def __enter__(self) -> "IsolatedSession":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def execute(
    func: Callable,
    args: tuple = (),
    kwargs: dict | None = None,
    *,
    timeout: float = 5.0,
    measure_memory: bool = False,
) -> ExecutionResult:
    """Run a single call in a fresh subprocess."""
    with IsolatedSession(func, timeout=timeout) as session:
        return session.run(args, kwargs or {}, timeout=timeout, measure_memory=measure_memory)


@dataclass
class Case:
    args: tuple = ()
    kwargs: dict = field(default_factory=dict)
    expected: Any = None
    size: int = 0
    tag: str = ""


@dataclass
class CaseOutcome:
    case: Case
    result: ExecutionResult
    passed: bool


@dataclass
class SolutionCheck:
    name: str
    outcomes: list[CaseOutcome]
    timeout: bool = False
    crashed: bool = False

    @property
    def passed(self) -> int:
        return sum(1 for o in self.outcomes if o.passed)

    @property
    def total(self) -> int:
        return len(self.outcomes)

    @property
    def first_failure(self) -> CaseOutcome | None:
        for o in self.outcomes:
            if not o.passed:
                return o
        return None


def _check_one(
    name: str,
    func: Callable,
    cases: list[Case],
    timeout: float,
) -> SolutionCheck:
    outcomes: list[CaseOutcome] = []
    timed_out = False
    crashed = False
    with IsolatedSession(func, timeout=timeout) as session:
        for case in cases:
            result = session.run(case.args, case.kwargs, timeout=timeout)
            if result.timed_out:
                timed_out = True
                outcomes.append(CaseOutcome(case=case, result=result, passed=False))
                # remaining cases are skipped — the process hung
                for leftover in cases[len(outcomes) :]:
                    outcomes.append(
                        CaseOutcome(
                            case=leftover,
                            result=ExecutionResult(status="timeout", error="skipped after timeout"),
                            passed=False,
                        )
                    )
                break
            if result.status == "error":
                crashed = True
                passed = False
            else:
                passed = values_equal(result.value, case.expected)
            outcomes.append(CaseOutcome(case=case, result=result, passed=passed))
    return SolutionCheck(name=name, outcomes=outcomes, timeout=timed_out, crashed=crashed)


def check_solutions_parallel(
    jobs: Iterable[tuple[str, Callable, list[Case]]],
    *,
    timeout: float = 5.0,
    max_workers: int | None = None,
) -> list[SolutionCheck]:
    """Correctness-check several solutions at once.

    Each solution lives in its own process. A hang in one job does not block
    the others because the supervisor threads wait independently.
    """
    job_list = list(jobs)
    if not job_list:
        return []
    workers = max_workers or min(len(job_list), (mp.cpu_count() or 2))
    results: dict[str, SolutionCheck] = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(_check_one, name, func, cases, timeout): name
            for name, func, cases in job_list
        }
        for fut in as_completed(futures):
            check = fut.result()
            results[check.name] = check
    return [results[name] for name, _, _ in job_list]

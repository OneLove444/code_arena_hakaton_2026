"""Contest checks and compatibility adapters for the shared ProcessExecutor."""

from __future__ import annotations

import math
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

from .common.enums import Status
from .common.models import RunConfig, TestCase
from .core.solution import Solution
from .execution.executor import ProcessExecutor


@dataclass
class ExecutionResult:
    status: str  # ok | error | timeout
    value: Any = None
    error: str | None = None
    traceback: str | None = None
    elapsed_s: float | None = None
    peak_memory_bytes: int | None = None
    execution_status: Status = Status.SUCCESS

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


class IsolatedSession:
    """Expose the original backend API using a ProcessExecutor session."""

    def __init__(
        self,
        func: Callable,
        timeout: float = 5.0,
        *,
        allow_mutation: bool = False,
        memory_limit: int | None = None,
    ) -> None:
        self.func = func
        self.timeout = timeout
        self.allow_mutation = allow_mutation
        self.memory_limit = memory_limit
        self._session = ProcessExecutor().session(
            Solution(getattr(func, "__name__", "solution"), "", func)
        )

    def run(
        self,
        args: tuple = (),
        kwargs: dict | None = None,
        *,
        timeout: float | None = None,
        measure_memory: bool = False,
    ) -> ExecutionResult:
        case = TestCase("backend", args, kwargs or {}, "", 0, 0)
        config = RunConfig(
            timeout=self.timeout if timeout is None else timeout, memory_limit=self.memory_limit
        )
        result = self._session.execute(
            case, config, allow_mutation=self.allow_mutation, measure_memory=measure_memory
        )
        if result.status == Status.TIME_LIMIT_EXCEEDED:
            return ExecutionResult(
                status="timeout", error=result.error, execution_status=result.status
            )
        if result.status != Status.SUCCESS:
            return ExecutionResult(
                status="error",
                error=result.error or result.status.value,
                traceback=result.traceback,
                execution_status=result.status,
            )
        return ExecutionResult(
            status="ok",
            value=result.output,
            elapsed_s=result.duration,
            peak_memory_bytes=result.peak_memory or 0,
        )

    def close(self) -> None:
        self._session.close()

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
    allow_mutation: bool = False,
    memory_limit: int | None = None,
) -> ExecutionResult:
    """Run a single call in a fresh subprocess."""
    with IsolatedSession(
        func, timeout=timeout, allow_mutation=allow_mutation, memory_limit=memory_limit
    ) as session:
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
    allow_mutation: bool,
    memory_limit: int | None,
) -> SolutionCheck:
    outcomes: list[CaseOutcome] = []
    timed_out = False
    crashed = False
    with IsolatedSession(
        func, timeout=timeout, allow_mutation=allow_mutation, memory_limit=memory_limit
    ) as session:
        for case in cases:
            result = session.run(case.args, case.kwargs, timeout=timeout)
            if result.timed_out:
                timed_out = True
                outcomes.append(CaseOutcome(case=case, result=result, passed=False))
                # remaining cases are skipped - the process hung
                for leftover in cases[len(outcomes) :]:
                    outcomes.append(
                        CaseOutcome(
                            case=leftover,
                            result=ExecutionResult(
                                status="timeout",
                                error="skipped after timeout",
                                execution_status=Status.TIME_LIMIT_EXCEEDED,
                            ),
                            passed=False,
                        )
                    )
                break
            if result.status == "error":
                crashed |= result.execution_status == Status.RUNTIME_ERROR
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
    allow_mutation: bool = False,
    memory_limit: int | None = None,
) -> list[SolutionCheck]:
    """Correctness-check several solutions at once.

    Each solution lives in its own process. A hang in one job does not block
    the others because the supervisor threads wait independently.
    """
    job_list = list(jobs)
    if not job_list:
        return []
    workers = max_workers or min(len(job_list), (os.cpu_count() or 2))
    results: dict[str, SolutionCheck] = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(_check_one, name, func, cases, timeout, allow_mutation, memory_limit): name
            for name, func, cases in job_list
        }
        for fut in as_completed(futures):
            check = fut.result()
            results[check.name] = check
    return [results[name] for name, _, _ in job_list]

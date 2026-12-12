"""Timing and peak-memory measurement for a solution on a test case."""

from __future__ import annotations

import statistics

from ..common.enums import Status
from ..common.models import ExecutionResult, RunConfig, TestCase
from ..core.solution import Solution
from ..execution.executor import ProcessExecutor


def median(values: list[float]) -> float:
    """Median of a list; missing/empty data yields +inf."""
    if not values:
        return float("inf")
    return float(statistics.median(values))


class Profiler:
    """Measure time and peak memory of one solution on one case.

    Each measurement runs the solution in a fresh subprocess
    (``ProcessExecutor``), so timeouts and crashes never affect the caller.
    Time is measured with ``perf_counter`` and peak memory with
    ``tracemalloc`` inside the worker (see ``execution.worker.Worker``).
    """

    def measure_time(self, solution: Solution, case: TestCase, config: RunConfig) -> ExecutionResult:
        with ProcessExecutor().session(solution) as session:
            return session.execute(case, config, measure_memory=False)

    def measure_memory(self, solution: Solution, case: TestCase, config: RunConfig) -> ExecutionResult:
        with ProcessExecutor().session(solution) as session:
            return session.execute(case, config, measure_memory=True)

    def profile(self, solution: Solution, case: TestCase, config: RunConfig) -> str:
        """Run both measurements and return a human-readable summary."""
        timed = self.measure_time(solution, case, config)
        mem = self.measure_memory(solution, case, config)
        failure = timed if timed.status != Status.SUCCESS else mem
        lines = [f"Solution {solution.id!r} · case {case.id!r}"]
        lines.append(f"  status:   {failure.status.value}")
        if failure.status != Status.SUCCESS and failure.error:
            lines.append(f"  error:    {failure.error}")
        if timed.duration is not None:
            lines.append(f"  time:     {timed.duration * 1000:.3f} ms")
        if mem.peak_memory is not None:
            lines.append(f"  peak mem: {mem.peak_memory / 1024:.1f} KiB")
        return "\n".join(lines)
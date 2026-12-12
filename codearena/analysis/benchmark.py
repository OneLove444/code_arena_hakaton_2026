"""Benchmarking: repeated runs, median time, and peak memory."""

from __future__ import annotations

from ..common.enums import Status
from ..common.models import BenchmarkResult, ExecutionResult, RunConfig, TestCase
from ..core.solution import Solution
from .profiler import Profiler, median


class Benchmark:
    """Summarize several executions of one solution on one case.

    Only *successful* executions contribute to the statistics. Time is the
    median of the successful runs, so a single slow outlier does not skew the
    result; peak memory is the *maximum* of the successful runs' peaks.

    A case with no successful execution reports ``median_time = inf`` and
    ``peak_memory = 0``, which never wins a ranking (see the time metric).
    """

    def summarize(self, case: TestCase, runs: list[ExecutionResult]) -> BenchmarkResult:
        # Failed runs (timeout, runtime error, ...) are excluded from statistics.
        ok = [r for r in runs if r.status == Status.SUCCESS]
        times = [r.duration for r in ok if r.duration is not None]
        peaks = [r.peak_memory for r in ok if r.peak_memory is not None]
        solution_id = runs[0].solution_id if runs else case.id
        return BenchmarkResult(
            solution_id=solution_id,
            size=case.size,
            category=case.category,
            median_time=median(times),
            peak_memory=max(peaks) if peaks else 0,
            repeats=len(ok),
        )

    def run(self, solution: Solution, case: TestCase, config: RunConfig) -> BenchmarkResult:
        profiler = Profiler()
        repeats = max(1, config.repeats)
        runs: list[ExecutionResult] = []
        for _ in range(repeats):
            timed = profiler.measure_time(solution, case, config)
            mem = profiler.measure_memory(solution, case, config)
            # Keep both measurements on one result so summarize has both fields.
            runs.append(
                ExecutionResult(
                    case.id,
                    solution.id,
                    timed.status,
                    output=timed.output,
                    error=timed.error,
                    duration=timed.duration,
                    peak_memory=mem.peak_memory,
                    stdout=timed.stdout or mem.stdout,
                    mutated=timed.mutated or mem.mutated,
                    traceback=timed.traceback,
                )
            )
        return self.summarize(case, runs)
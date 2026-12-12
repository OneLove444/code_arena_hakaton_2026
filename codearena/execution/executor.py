import math
import multiprocessing as mp
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from itertools import product
from multiprocessing.connection import Connection

from ..common.enums import Status
from ..common.models import ExecutionResult, RunConfig, TestCase
from ..core.solution import Solution
from .watchdog import Watchdog
from .worker import Worker


def _run_child(sender: Connection, solution: Solution, case: TestCase, config: RunConfig) -> None:
    with sender:
        result = Worker().run(solution, case, config)
        try:
            sender.send(result)
        except Exception as exc:
            # Pickling happens before the pipe write, so an invalid return value
            # can still be reported to the parent.
            sender.send(ExecutionResult(case.id, solution.id, Status.RUNTIME_ERROR,
                                        error=f"Cannot send result: {type(exc).__name__}: {exc}"))


class ProcessExecutor:
    def execute(self, solution: Solution, case: TestCase, config: RunConfig, *, allow_mutation: bool = False) -> ExecutionResult:
        if not math.isfinite(config.timeout) or config.timeout <= 0:
            raise ValueError("timeout must be positive and finite")
        ctx = mp.get_context("spawn")
        receiver, sender = ctx.Pipe(duplex=False)
        process = ctx.Process(target=_run_child, args=(sender, solution, case, config), daemon=True)
        with receiver, sender:
            try:
                process.start()
            except Exception as exc:
                process.close()
                return ExecutionResult(case.id, solution.id, Status.RUNTIME_ERROR,
                                       error=f"Cannot start worker: {type(exc).__name__}: {exc}")
            sender.close()
            # Drain concurrently: a large payload could otherwise fill the
            # pipe and prevent an already finished solution from exiting.
            with ThreadPoolExecutor(max_workers=1) as reader:
                try:
                    reply = reader.submit(receiver.recv)
                    if not Watchdog().wait_or_terminate(process, config.timeout):
                        return ExecutionResult(case.id, solution.id, Status.TIME_LIMIT_EXCEEDED,
                                               error=f"Timeout after {config.timeout}s")
                    try:
                        result = reply.result()
                    except Exception as exc:
                        return ExecutionResult(case.id, solution.id, Status.RUNTIME_ERROR,
                                               error=f"Missing worker result (exit {process.exitcode}): {exc!r}")
                finally:
                    if process.is_alive():
                        Watchdog().wait_or_terminate(process, 0)
                    process.close()

        if result.status == Status.SUCCESS and result.mutated and not allow_mutation:
            result.status = Status.INPUT_MUTATION
        return result

    def execute_many(self, solutions: list[Solution], cases: list[TestCase], config: RunConfig, *, allow_mutation: bool = False) -> list[ExecutionResult]:
        """Run all solution/case pairs; results follow solution then case order."""
        def run_pair(pair):
            solution, case = pair
            return self.execute(solution, case, config, allow_mutation=allow_mutation)

        workers = min(len(solutions) * len(cases), os.cpu_count() or 1)
        if not workers:
            return []
        with ThreadPoolExecutor(max_workers=workers) as pool:
            return list(pool.map(run_pair, product(solutions, cases)))

    def check_stability(self, runs: list[ExecutionResult]) -> ExecutionResult:
        """Compare outcomes from repeated executions of one solution on one case."""
        if not runs:
            raise ValueError("at least one execution is required")
        first = runs[0]
        if any((r.test_id, r.solution_id) != (first.test_id, first.solution_id) for r in runs):
            raise ValueError("all runs must use the same solution and test case")
        for run in runs[1:]:
            if (run.status, run.output, run.error, run.mutated) != (
                first.status, first.output, first.error, first.mutated
            ):
                return replace(first, status=Status.NON_DETERMINISTIC, error="Repeated executions disagree")
        return first

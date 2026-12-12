import io
import math
import pickle
import sys
from pathlib import Path
from types import FunctionType
import multiprocessing as mp
import os
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import replace
from itertools import product
from multiprocessing.connection import Connection

from ..common.enums import Status
from ..common.models import ExecutionResult, RunConfig, TestCase
from ..core.registry import _load_module
from ..core.solution import Solution
from .watchdog import Watchdog
from .worker import Worker


def _load_discovered_function(path, name):
    return getattr(_load_module(Path(path)), name)


class _SolutionPickler(pickle.Pickler):
    def reducer_override(self, obj):
        if isinstance(obj, FunctionType) and obj.__module__.startswith("codearena_disc_"):
            module = sys.modules[obj.__module__]
            if getattr(module, obj.__name__, None) is obj:
                return _load_discovered_function, (module.__file__, obj.__name__)
        return NotImplemented


def _run_child(pipe: Connection, payload: bytes) -> None:
    with pipe:
        solution = pickle.loads(payload)
        while True:
            try:
                case, config, measure_memory = pipe.recv()
            except EOFError:
                return
            result = Worker().run(solution, case, config, measure_memory=measure_memory)
            try:
                pipe.send(result)
            except Exception as exc:
                pipe.send(
                    ExecutionResult(
                        case.id,
                        solution.id,
                        Status.RUNTIME_ERROR,
                        error=f"Cannot send result: {type(exc).__name__}: {exc}",
                    )
                )


class ProcessSession:
    """Sequential requests to one solution; replace its worker after failure."""

    def __init__(self, solution: Solution):
        self.solution = solution
        self.process = None
        self.pipe = None
        self.io = ThreadPoolExecutor(max_workers=1)

    def _start(self):
        ctx = mp.get_context("spawn")
        buffer = io.BytesIO()
        _SolutionPickler(buffer).dump(self.solution)
        self.pipe, child = ctx.Pipe()
        process = ctx.Process(target=_run_child, args=(child, buffer.getvalue()), daemon=True)
        try:
            process.start()
            self.process = process
        except BaseException:
            self.pipe.close()
            process.close()
            raise
        finally:
            child.close()

    def _stop(self):
        if self.process is not None:
            self.pipe.close()
            Watchdog().wait_or_terminate(self.process, 0)
            self.process.close()
            self.process = None

    def _exchange(self, case, config, measure_memory):
        self.pipe.send((case, config, measure_memory))
        return self.pipe.recv()

    def execute(self, case, config, *, allow_mutation=None, measure_memory=False):
        if not math.isfinite(config.timeout) or config.timeout <= 0:
            raise ValueError("timeout must be positive and finite")
        try:
            if self.process is None:
                self._start()
            reply = self.io.submit(self._exchange, case, config, measure_memory)
            if not wait([reply], timeout=config.timeout).done:
                self._stop()
                # Finish the interrupted exchange before reusing this session.
                wait([reply])
                return ExecutionResult(
                    case.id,
                    self.solution.id,
                    Status.TIME_LIMIT_EXCEEDED,
                    error=f"Timeout after {config.timeout}s",
                )
            result = reply.result()
        except Exception as exc:
            code = None
            if self.process is not None:
                self.process.join(0.1)
                code = self.process.exitcode
            self._stop()
            return ExecutionResult(
                case.id,
                self.solution.id,
                Status.RUNTIME_ERROR,
                error=f"Worker error (exit {code}): {exc!r}",
            )
        if allow_mutation is None:
            allow_mutation = config.allow_mutation
        if result.status == Status.SUCCESS and result.mutated and not allow_mutation:
            result.status = Status.INPUT_MUTATION
        return result

    def close(self):
        self._stop()
        self.io.shutdown()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class ProcessExecutor:
    def session(self, solution: Solution) -> ProcessSession:
        return ProcessSession(solution)

    def execute(
        self, solution: Solution, case: TestCase, config: RunConfig, *, allow_mutation: bool | None = None
    ) -> ExecutionResult:
        with self.session(solution) as session:
            return session.execute(case, config, allow_mutation=allow_mutation)

    def execute_many(
        self,
        solutions: list[Solution],
        cases: list[TestCase],
        config: RunConfig,
        *,
        allow_mutation: bool | None = None,
    ) -> list[ExecutionResult]:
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
                first.status,
                first.output,
                first.error,
                first.mutated,
            ):
                return replace(
                    first, status=Status.NON_DETERMINISTIC, error="Repeated executions disagree"
                )
        return first

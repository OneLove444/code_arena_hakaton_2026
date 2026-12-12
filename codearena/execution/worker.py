import io
import pickle
import traceback
import tracemalloc
from contextlib import redirect_stdout
from time import perf_counter

from ..common.enums import Status
from ..common.models import ExecutionResult, RunConfig, TestCase
from ..core.solution import Solution
from .limits import ResourceLimits


class Worker:
    def run(
        self, solution: Solution, case: TestCase, config: RunConfig, *, measure_memory: bool = False
    ) -> ExecutionResult:
        """Run inside the child. The executor applies the task's mutation policy."""
        result = ExecutionResult(case.id, solution.id, Status.SUCCESS)
        stream = io.StringIO()
        inputs = (case.args, case.kwargs)
        try:
            ResourceLimits().apply(config)
            before = pickle.dumps(inputs)
            with redirect_stdout(stream):
                if measure_memory:
                    tracemalloc.start()
                start = perf_counter()
                try:
                    result.output = solution.function(*case.args, **case.kwargs)
                finally:
                    result.duration = perf_counter() - start
                    if measure_memory:
                        result.peak_memory = tracemalloc.get_traced_memory()[1]
                        tracemalloc.stop()
                    result.mutated = pickle.dumps(inputs) != before
        except MemoryError as exc:
            result.status = (
                Status.MEMORY_LIMIT_EXCEEDED if config.memory_limit else Status.RUNTIME_ERROR
            )
            result.error = f"MemoryError: {exc}"
        except BaseException as exc:
            result.status = Status.RUNTIME_ERROR
            result.error = f"{type(exc).__name__}: {exc}"
            result.traceback = traceback.format_exc()
        result.stdout = stream.getvalue()
        return result

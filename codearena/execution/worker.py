import io
import pickle
from contextlib import redirect_stdout
from time import perf_counter

from ..common.enums import Status
from ..common.models import ExecutionResult, RunConfig, TestCase
from ..core.solution import Solution
from .limits import ResourceLimits


class Worker:
    def run(self, solution: Solution, case: TestCase, config: RunConfig) -> ExecutionResult:
        """Run inside the child. The executor applies the task's mutation policy."""
        result = ExecutionResult(case.id, solution.id, Status.SUCCESS)
        stream = io.StringIO()
        inputs = (case.args, case.kwargs)
        try:
            ResourceLimits().apply(config)
            before = pickle.dumps(inputs)
            start = perf_counter()
            try:
                with redirect_stdout(stream):
                    result.output = solution.function(*case.args, **case.kwargs)
            finally:
                result.duration = perf_counter() - start
                result.mutated = pickle.dumps(inputs) != before
        except MemoryError as exc:
            result.status = Status.MEMORY_LIMIT_EXCEEDED if config.memory_limit else Status.RUNTIME_ERROR
            result.error = f"MemoryError: {exc}"
        except BaseException as exc:
            result.status = Status.RUNTIME_ERROR
            result.error = f"{type(exc).__name__}: {exc}"
        result.stdout = stream.getvalue()
        return result

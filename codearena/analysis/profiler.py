from ..common.models import ExecutionResult, RunConfig, TestCase
from ..core.solution import Solution


class Profiler:
    def measure_time(self, solution: Solution, case: TestCase, config: RunConfig) -> ExecutionResult:
        raise NotImplementedError

    def measure_memory(self, solution: Solution, case: TestCase, config: RunConfig) -> ExecutionResult:
        raise NotImplementedError

    def profile(self, solution: Solution, case: TestCase, config: RunConfig) -> str:
        raise NotImplementedError

from ..common.models import ExecutionResult, RunConfig, TestCase
from ..core.solution import Solution


class Worker:
    def run(self, solution: Solution, case: TestCase, config: RunConfig) -> ExecutionResult:
        raise NotImplementedError

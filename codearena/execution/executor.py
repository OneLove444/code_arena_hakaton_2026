from ..common.models import ExecutionResult, RunConfig, TestCase
from ..core.solution import Solution


class ProcessExecutor:
    def execute(self, solution: Solution, case: TestCase, config: RunConfig, *, allow_mutation: bool = False) -> ExecutionResult:
        raise NotImplementedError

    def execute_many(self, solutions: list[Solution], cases: list[TestCase], config: RunConfig, *, allow_mutation: bool = False) -> list[ExecutionResult]:
        raise NotImplementedError

    def check_stability(self, runs: list[ExecutionResult]) -> ExecutionResult:
        raise NotImplementedError

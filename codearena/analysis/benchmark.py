from ..common.models import BenchmarkResult, ExecutionResult, RunConfig, TestCase
from ..core.solution import Solution


class Benchmark:
    def run(self, solution: Solution, case: TestCase, config: RunConfig) -> BenchmarkResult:
        raise NotImplementedError

    def summarize(self, case: TestCase, runs: list[ExecutionResult]) -> BenchmarkResult:
        raise NotImplementedError

from ..common.models import BenchmarkResult, TestCase


class AdaptiveTesting:
    def mutate(self, case: TestCase, seed: int) -> TestCase:
        raise NotImplementedError

    def select(self, samples: list[tuple[TestCase, BenchmarkResult]], count: int) -> list[TestCase]:
        raise NotImplementedError

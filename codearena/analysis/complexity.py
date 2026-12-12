from ..common.models import BenchmarkResult, ComplexityEstimate


class ComplexityAnalyzer:
    def estimate(self, samples: list[BenchmarkResult]) -> ComplexityEstimate:
        raise NotImplementedError

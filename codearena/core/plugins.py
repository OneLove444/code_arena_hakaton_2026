from typing import Protocol

from ..common.models import CheckResult, ExecutionResult, Experiment, TestCase


class Generator(Protocol):
    def generate(self, size: int) -> TestCase:
        raise NotImplementedError


class Metric(Protocol):
    def calculate(self, result: ExecutionResult) -> float:
        raise NotImplementedError


class Checker(Protocol):
    def check(self, case: TestCase, result: ExecutionResult, reference: ExecutionResult | None) -> CheckResult:
        raise NotImplementedError


class Reporter(Protocol):
    def render(self, experiment: Experiment) -> str:
        raise NotImplementedError

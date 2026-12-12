from dataclasses import dataclass

from ..common.models import CheckResult, ExecutionResult, TestCase
from ..core.task import Task


@dataclass
class CorrectnessChecker:
    task: Task

    def check(self, case: TestCase, result: ExecutionResult, reference: ExecutionResult | None) -> CheckResult:
        raise NotImplementedError

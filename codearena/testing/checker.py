"""Compare already-executed results. Never run user algorithms here."""
from dataclasses import dataclass
from math import isclose

from ..common.enums import Status
from ..common.models import CheckResult, ExecutionResult, TestCase
from ..core.task import Task
from .properties import PropertyChecker


def _equal(a: object, b: object) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and (isinstance(a, float) or isinstance(b, float)):
        return isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(_equal(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_equal(a[k], b[k]) for k in a)
    return bool(a == b)


@dataclass
class CorrectnessChecker:
    task: Task

    def check(self, case: TestCase, result: ExecutionResult, reference: ExecutionResult | None) -> CheckResult:
        if result.test_id != case.id or (reference is not None and reference.test_id != case.id):
            raise ValueError("ExecutionResult belongs to another test case")
        if reference is not None and reference.status != Status.SUCCESS:
            # No INVALID_REFERENCE status in the shared enum. Do not penalize a solution.
            raise ValueError(f"Reference failed: {reference.status.value}: {reference.error or ''}")
        if self.task.reference is not None and reference is None:
            raise ValueError("Reference ExecutionResult is required")
        if reference is None and not self.task.properties:
            raise ValueError("A reference or at least one property is required")
        expected = reference.output if reference is not None else None
        if result.status != Status.SUCCESS:
            return CheckResult(result, result.status, expected, result.error or result.status.value)
        if result.mutated and not self.task.allow_mutation:
            return CheckResult(result, Status.INPUT_MUTATION, expected, "Input mutation is forbidden")
        if reference is not None and not _equal(expected, result.output):
            return CheckResult(result, Status.WRONG_ANSWER, expected, "Output differs from reference")
        issues = PropertyChecker().evaluate(self.task.properties, case, result.output)
        if issues:
            return CheckResult(result, Status.WRONG_ANSWER, expected, "; ".join(issues))
        return CheckResult(result, Status.SUCCESS, expected)

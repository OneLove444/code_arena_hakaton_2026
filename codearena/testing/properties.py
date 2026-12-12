"""Adapt human-friendly properties to the common Predicate protocol."""
import inspect
from copy import deepcopy

from ..common.models import Algorithm, Predicate, TestCase


class PropertyChecker:
    def adapt(self, function: Algorithm) -> Predicate:
        params = list(inspect.signature(function).parameters.values())
        if len(params) != 2 or any(p.kind not in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD) for p in params):
            raise TypeError("Property must accept (input, output) or (case, output)")
        first = params[0]
        case_style = (first.name in {"case", "test_case"}
                      or first.annotation is TestCase or first.annotation == "TestCase")

        def predicate(case: TestCase, output: object) -> bool:
            if case_style:
                return bool(function(case, output))
            values = [*case.args, *case.kwargs.values()]
            if len(values) != 1:
                raise ValueError("Multiple inputs require a property(case, output)")
            return bool(function(values[0], output))

        predicate.__name__ = getattr(function, "__name__", type(function).__name__)
        return predicate

    def evaluate(self, properties: list[Predicate], case: TestCase, output: object) -> list[str]:
        errors = []
        for prop in properties:
            name = getattr(prop, "__name__", type(prop).__name__)
            try:
                if not prop(deepcopy(case), deepcopy(output)):
                    errors.append(f"{name}: returned False")
            except Exception as exc:
                errors.append(f"{name}: {type(exc).__name__}: {exc}")
        return errors

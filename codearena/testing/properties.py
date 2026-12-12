from ..common.models import Algorithm, Predicate, TestCase


class PropertyChecker:
    def adapt(self, function: Algorithm) -> Predicate:
        raise NotImplementedError

    def evaluate(self, properties: list[Predicate], case: TestCase, output: object) -> list[str]:
        raise NotImplementedError

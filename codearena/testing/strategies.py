from ..common.models import TestCase
from ..core.schemas import Schema


class RandomStrategy:
    def generate(self, schema: Schema, size: int, seed: int) -> TestCase:
        raise NotImplementedError


class BoundaryStrategy:
    def generate(self, schema: Schema, size: int, seed: int) -> TestCase:
        raise NotImplementedError


class SchemaStrategy:
    def generate(self, schema: Schema, size: int, seed: int) -> TestCase:
        raise NotImplementedError

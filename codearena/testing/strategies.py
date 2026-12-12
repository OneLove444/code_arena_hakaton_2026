"""Deterministic strategies for the shared Integer and Array schemas."""
import random
from copy import deepcopy

from ..common.models import TestCase
from ..core.schemas import Array, Integer, Schema

PATTERNS = ("random", "sorted", "reversed", "duplicates", "constant", "nearly_sorted", "boundary")


def _validate_schema(schema: Schema) -> None:
    # Schema.validate is still a stub in core; do not depend on it yet.
    if isinstance(schema, Integer):
        if type(schema.min) is not int or type(schema.max) is not int or schema.min > schema.max:
            raise ValueError("Invalid Integer bounds")
    elif isinstance(schema, Array):
        if (type(schema.min_size) is not int or type(schema.max_size) is not int
                or not 0 <= schema.min_size <= schema.max_size):
            raise ValueError("Invalid Array bounds")
        _validate_schema(schema.items)
    else:
        raise TypeError(f"Unsupported schema: {type(schema).__name__}")


def _validate_size(size: int) -> None:
    if type(size) is not int or size < 0:
        raise ValueError("size must be a non-negative integer")


def _arrange(values: list, pattern: str, rng: random.Random) -> list:
    if pattern in ("sorted", "reversed", "nearly_sorted"):
        values.sort(reverse=pattern == "reversed")
        if pattern == "nearly_sorted" and len(values) > 1:
            i = rng.randrange(len(values) - 1)
            values[i], values[i + 1] = values[i + 1], values[i]
    return values


def _schema_value(schema: Schema, size: int, rng: random.Random, pattern: str):
    if isinstance(schema, Integer):
        if pattern == "boundary":
            return rng.choice([schema.min, schema.max, min(schema.max, max(0, schema.min))])
        return rng.randint(schema.min, schema.max)
    if isinstance(schema, Array):
        n = max(schema.min_size, min(size, schema.max_size))
        if pattern == "boundary":
            n = rng.choice([schema.min_size, min(schema.max_size, max(1, schema.min_size)), n])
        # Avoid quadratic expansion of nested arrays unless schema requires it.
        def item():
            return _schema_value(schema.items, min(size, 8), rng,
                                 "boundary" if pattern == "boundary" else "random")
        if n and pattern in ("constant", "duplicates"):
            pool = [item() for _ in range(1 if pattern == "constant" else min(max(1, n - 1), 3))]
            return [deepcopy(rng.choice(pool)) for _ in range(n)]
        return _arrange([item() for _ in range(n)], pattern, rng)
    raise TypeError(f"Unsupported schema: {type(schema).__name__}")


def _case(schema: Schema, size: int, seed: int, pattern: str) -> TestCase:
    _validate_size(size)
    _validate_schema(schema)
    value = _schema_value(schema, size, random.Random(seed), pattern)
    return TestCase(f"{pattern}:{seed}:{size}", (value,), {}, pattern,
                    len(value) if isinstance(value, list) else size, seed)


class RandomStrategy:
    def generate(self, schema: Schema, size: int, seed: int) -> TestCase:
        return _case(schema, size, seed, "random")


class BoundaryStrategy:
    def generate(self, schema: Schema, size: int, seed: int) -> TestCase:
        return _case(schema, size, seed, "boundary")


class SchemaStrategy:
    def generate(self, schema: Schema, size: int, seed: int) -> TestCase:
        return _case(schema, size, seed, "random")

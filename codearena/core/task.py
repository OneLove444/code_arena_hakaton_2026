from __future__ import annotations

import inspect
from collections.abc import Callable
from dataclasses import dataclass, field

from ..common.models import Algorithm, Predicate
from .schemas import Schema


@dataclass
class Task:
    """Canonical task. `func` is an alias of `reference` for the public Arena API."""

    name: str
    reference: Algorithm | None = None
    input_schema: Schema | None = None
    allow_mutation: bool = False
    properties: list[Predicate] = field(default_factory=list)
    generator: Callable | None = None
    func: Algorithm | None = field(default=None, repr=False, compare=False)
    signature: inspect.Signature | None = field(init=False, default=None, repr=False)

    def __post_init__(self) -> None:
        if self.reference is None:
            self.reference = self.func
        if self.func is None:
            self.func = self.reference
        if self.reference is not None:
            self.signature = inspect.signature(self.reference)

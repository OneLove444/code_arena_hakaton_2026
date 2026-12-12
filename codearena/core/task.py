from dataclasses import dataclass, field

from ..common.models import Algorithm, Predicate
from .schemas import Schema


@dataclass
class Task:
    name: str
    reference: Algorithm | None
    input_schema: Schema | None = None
    allow_mutation: bool = False
    properties: list[Predicate] = field(default_factory=list)

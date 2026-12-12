from dataclasses import dataclass


class Schema:
    def validate(self, value: object) -> bool:
        raise NotImplementedError


@dataclass
class Integer(Schema):
    min: int
    max: int


@dataclass
class Array(Schema):
    items: Schema
    min_size: int
    max_size: int

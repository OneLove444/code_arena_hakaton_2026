from dataclasses import dataclass


class Schema:
    def validate(self, value: object) -> bool:
        raise NotImplementedError


@dataclass
class Integer(Schema):
    min: int
    max: int

    def validate(self, value: object) -> bool:
        return type(value) is int and self.min <= value <= self.max


@dataclass
class Array(Schema):
    items: Schema
    min_size: int
    max_size: int

    def validate(self, value: object) -> bool:
        if type(value) is not list:
            return False
        if not (self.min_size <= len(value) <= self.max_size):
            return False
        return all(self.items.validate(item) for item in value)

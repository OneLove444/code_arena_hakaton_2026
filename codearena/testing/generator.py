from dataclasses import dataclass

from ..common.models import TestCase
from ..core.task import Task


@dataclass
class TestGenerator:
    task: Task
    seed: int = 0

    def generate(self, size: int) -> TestCase:
        raise NotImplementedError

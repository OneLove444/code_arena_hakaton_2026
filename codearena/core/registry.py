from pathlib import Path

from ..common.models import Algorithm
from .solution import Solution
from .task import Task


class Registry:
    def register_task(self, task: Task) -> Task:
        raise NotImplementedError

    def register_solution(self, solution: Solution) -> Solution:
        raise NotImplementedError

    def get_task(self, name: str) -> Task:
        raise NotImplementedError

    def solutions(self, task: str) -> list[Solution]:
        raise NotImplementedError

    def validate_signature(self, task: Task, function: Algorithm) -> None:
        raise NotImplementedError

    def discover(self, directory: Path) -> list[Solution]:
        raise NotImplementedError

from collections.abc import Callable, Sequence
from typing import TypeVar

from ..common.models import Algorithm, ExecutionResult, Experiment, TestCase
from .plugins import Checker, Reporter
from .schemas import Schema

F = TypeVar("F", bound=Algorithm)


class Arena:
    def task(self, *, input_schema: Schema | None = None, allow_mutation: bool = False) -> Callable[[F], F]:
        raise NotImplementedError

    def solution(self, *, task: str) -> Callable[[F], F]:
        raise NotImplementedError

    def property(self, *, task: str) -> Callable[[F], F]:
        raise NotImplementedError

    def metric(self, *, name: str) -> Callable[[Callable[[ExecutionResult], float]], Callable[[ExecutionResult], float]]:
        raise NotImplementedError

    def generator(self, *, name: str) -> Callable[[Callable[[int], TestCase]], Callable[[int], TestCase]]:
        raise NotImplementedError

    def register_checker(self, name: str, checker: Checker) -> None:
        raise NotImplementedError

    def register_reporter(self, name: str, reporter: Reporter) -> None:
        raise NotImplementedError

    def run(
        self, task: str, *, tests: int = 100, sizes: Sequence[int] = (100, 1000, 10000),
        timeout: float = 3.0, repeats: int = 5, adaptive: bool = False,
        seed: int = 0, memory_limit: int | None = None,
    ) -> Experiment:
        raise NotImplementedError

    def report(self, format: str = "html") -> str:
        raise NotImplementedError

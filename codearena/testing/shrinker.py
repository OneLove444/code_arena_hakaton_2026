from collections.abc import Callable

from ..common.models import TestCase


class Shrinker:
    def shrink(self, case: TestCase, fails: Callable[[TestCase], bool]) -> TestCase:
        raise NotImplementedError

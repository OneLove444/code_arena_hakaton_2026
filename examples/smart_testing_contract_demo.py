"""Standalone demonstration of the testing module, without the unfinished core."""
from copy import deepcopy
from codearena.common.enums import Status
from codearena.common.models import ExecutionResult, TestCase
from codearena.core.schemas import Array, Integer
from codearena.core.task import Task
from codearena.testing.checker import CorrectnessChecker
from codearena.testing.generator import TestGenerator
from codearena.testing.shrinker import Shrinker


def reference(data: list[int]):
    return sorted(data)


def broken_sort(data: list[int]):
    return sorted(set(data))


def main():
    task = Task('sorting', reference, Array(Integer(-1000, 1000), 0, 10000))
    generator = TestGenerator(task, seed=42)
    checker = CorrectnessChecker(task)

    def check(case, solution):
        # Only for this demonstration: production uses the process executor.
        expected = reference(*deepcopy(case.args), **deepcopy(case.kwargs))
        output = solution(*deepcopy(case.args), **deepcopy(case.kwargs))
        return checker.check(case, ExecutionResult(case.id, 'solution', Status.SUCCESS, output),
                             ExecutionResult(case.id, 'reference', Status.SUCCESS, expected))

    cases = [generator.generate(100) for _ in range(14)]
    print('Categories:', ', '.join(dict.fromkeys(c.category for c in cases)))
    for solution in (reference, broken_sort):
        print(solution.__name__, sum(check(c, solution).status == Status.SUCCESS for c in cases), '/', len(cases))
    original = TestCase('large', (list(range(500))*2,), {}, 'duplicates', 1000, 42)
    shrinker = Shrinker()
    minimal = shrinker.shrink(original, lambda c: check(c, broken_sort).status == Status.WRONG_ANSWER)
    failure = check(minimal, broken_sort)
    print(f'Shrunk {original.size} -> {minimal.size} elements in {shrinker.attempts} attempts')
    print('Input:', minimal.args[0], 'Expected:', failure.expected, 'Actual:', failure.execution.output)


if __name__ == '__main__':
    main()

"""From the repository root, run python -m examples.execution_demo."""

from codearena.common.models import RunConfig, TestCase
from codearena.core.solution import Solution
from codearena.execution.executor import ProcessExecutor


def inplace(data):
    data.sort()
    return data


def hangs(data):
    while True:
        pass


if __name__ == "__main__":
    case = TestCase("three-numbers", ([3, 1, 2],), {}, "demo", 3, 0)
    solutions = [Solution(fn.__name__, "sort", fn) for fn in (sorted, inplace, hangs)]
    for result in ProcessExecutor().execute_many(solutions, [case], RunConfig(timeout=2)):
        print(result.solution_id, result.status.value, result.output)

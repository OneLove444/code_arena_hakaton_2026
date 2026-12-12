import os
import sys
import time
from dataclasses import replace

import pytest

from codearena.common.enums import Status
from codearena.common.models import RunConfig, TestCase as ArenaCase
from codearena.core.solution import Solution
from codearena.execution.executor import ProcessExecutor


def edit(data, *, options):
    print("sorting")
    options["history"].append(1)
    return sorted(data)


def fail(data, **kwargs):
    print("before error")
    raise ValueError("broken")


def hang(*args, **kwargs):
    while True:
        time.sleep(1)


def crash(*args, **kwargs):
    os._exit(7)


def large(*args, **kwargs):
    return bytes(1024 * 1024)


def bad_output(*args, **kwargs):
    return lambda: None


def allocate(*args, **kwargs):
    return len(bytearray(512 * 1024 * 1024))


def solution(fn):
    return Solution(fn.__name__, "sort", fn)


case = ArenaCase("demo", ([3, 1, 2],), {"options": {"history": []}}, "example", 3, 0)
executor = ProcessExecutor()


@pytest.mark.parametrize("allowed,status", [(False, Status.INPUT_MUTATION), (True, Status.SUCCESS)])
def test_mutated_keyword_and_stdout(allowed, status):
    r = executor.execute(solution(edit), case, RunConfig(), allow_mutation=allowed)
    assert (r.solution_id, r.test_id, r.status) == ("edit", "demo", status)
    assert r.mutated and r.stdout == "sorting\n" and r.output == [1, 2, 3]
    assert case.kwargs["options"]["history"] == []


def test_parallel_timeout_errors_and_large_payload():
    results = executor.execute_many([solution(fn) for fn in (hang, fail, crash, large, bad_output)],
                                    [case], RunConfig(timeout=2))
    timeout, failure, abrupt, success, invalid = results
    assert timeout.status == Status.TIME_LIMIT_EXCEEDED
    assert failure.status == Status.RUNTIME_ERROR and "broken" in failure.error
    assert failure.stdout == "before error\n"
    assert abrupt.status == Status.RUNTIME_ERROR and "exit 7" in abrupt.error
    assert success.status == Status.SUCCESS and len(success.output) == 1024 * 1024
    assert invalid.status == Status.RUNTIME_ERROR and "Cannot send result" in invalid.error


def test_sequence_of_cases_and_stability():
    cases = [replace(case, id=str(x), args=([x],), kwargs={}) for x in (1, 1, 2)]
    a, b, c = executor.execute_many([solution(sorted)], cases, RunConfig())
    assert [r.output for r in (a, b, c)] == [[1], [1], [2]]
    assert executor.check_stability([a, b]).status == Status.SUCCESS
    assert executor.check_stability([a, replace(a, output=[])]).status == Status.NON_DETERMINISTIC
    with pytest.raises(ValueError):
        executor.check_stability([a, c])


@pytest.mark.skipif(sys.platform != "linux", reason="RLIMIT_AS is supported on Linux")
def test_linux_memory_limit():
    result = executor.execute(solution(allocate), case, RunConfig(memory_limit=256 * 1024 * 1024))
    assert result.status == Status.MEMORY_LIMIT_EXCEEDED

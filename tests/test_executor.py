from __future__ import annotations

from codearena.executor import (
    Case,
    IsolatedSession,
    check_solutions_parallel,
    execute,
    values_equal,
)


def add(x: int, y: int) -> int:
    return x + y


def boom(x: int) -> int:
    raise ValueError("nope")


def hang(x: int) -> int:
    while True:
        pass


def double(data: list[int]) -> list[int]:
    return [v * 2 for v in data]


def ident(data: list[int]) -> list[int]:
    return list(data)


def test_values_equal_floats_and_lists():
    assert values_equal(1.0, 1.0000000001)
    assert values_equal([1, 2], (1, 2))
    assert not values_equal([1, 2], [1, 3])


def test_execute_ok():
    result = execute(add, (2, 3), timeout=2.0)
    assert result.ok
    assert result.value == 5


def test_execute_error():
    result = execute(boom, (1,), timeout=2.0)
    assert result.status == "error"
    assert "ValueError" in (result.error or "")


def test_execute_timeout():
    result = execute(hang, (1,), timeout=0.4)
    assert result.timed_out


def test_session_survives_after_timeout():
    with IsolatedSession(hang, timeout=0.4) as session:
        first = session.run((1,), timeout=0.4)
        assert first.timed_out
    with IsolatedSession(add, timeout=2.0) as session:
        second = session.run((4, 5), timeout=2.0)
        assert second.ok and second.value == 9


def test_parallel_hang_does_not_block_other_solution():
    cases = [
        Case(args=([1, 2],), expected=[1, 2], size=2),
        Case(args=([3, 1],), expected=[3, 1], size=2),
    ]
    checks = check_solutions_parallel(
        [
            ("hang", hang, cases),
            ("ident", ident, cases),
        ],
        timeout=0.5,
        max_workers=2,
    )
    by_name = {c.name: c for c in checks}
    assert by_name["hang"].timeout
    assert by_name["ident"].passed == 2
    assert by_name["ident"].first_failure is None


def test_correctness_mismatch():
    cases = [Case(args=([1, 2],), expected=[1, 2], size=2)]
    checks = check_solutions_parallel([("double", double, cases)], timeout=2.0)
    assert checks[0].passed == 0


def session_step(command):
    import os
    import time

    if command == "hang":
        time.sleep(20)
    return os.getpid()


def test_backend_reuses_shared_worker_and_recovers_after_timeout():
    with IsolatedSession(session_step, timeout=3) as session:
        first = session.run(("pid",))
        assert first.ok
        assert session.run(("pid",)).value == first.value
        assert session.run(("hang",), timeout=0.1).timed_out
        recovered = session.run(("pid",))
        assert recovered.ok and recovered.value != first.value


def _in_place(data):
    data.sort()
    return data


def test_adapter_mutation_policy():
    from codearena.common.enums import Status
    denied = execute(_in_place, ([3, 1],))
    allowed = execute(_in_place, ([3, 1],), allow_mutation=True)
    assert denied.execution_status == Status.INPUT_MUTATION and not denied.ok
    assert allowed.execution_status == Status.SUCCESS and allowed.ok

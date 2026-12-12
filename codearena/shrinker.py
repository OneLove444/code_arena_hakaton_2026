"""Minimize failing inputs (delta-debugging style)."""

from __future__ import annotations

from typing import Any, Callable

from .executor import IsolatedSession, values_equal
from .registry import CounterExample


def _payload_len(args: tuple, kwargs: dict) -> int:
    total = 0
    for v in list(args) + list(kwargs.values()):
        if isinstance(v, (list, tuple, str, dict, bytes)):
            total += len(v)
        else:
            total += 1
    return total


def _replace_arg(args: tuple, kwargs: dict, index: int, value: Any) -> tuple[tuple, dict]:
    seq = list(args) + list(kwargs.items())
    if index < len(args):
        new_args = list(args)
        new_args[index] = value
        return tuple(new_args), dict(kwargs)
    key = list(kwargs.keys())[index - len(args)]
    new_kw = dict(kwargs)
    new_kw[key] = value
    return args, new_kw


def _get_values(args: tuple, kwargs: dict) -> list[Any]:
    return list(args) + list(kwargs.values())


def _shrink_int(value: int) -> list[int]:
    out = []
    for cand in (0, 1, -1, value // 2, value - 1 if value > 0 else value + 1):
        if cand != value:
            out.append(cand)
    return out


def _shrink_str(value: str) -> list[str]:
    out = [""]
    if len(value) > 1:
        out.append(value[: len(value) // 2])
        out.append(value[len(value) // 2 :])
        out.append(value[:-1])
        out.append(value[1:])
    if value and value != "a":
        out.append("a" * min(len(value), 3))
    return [s for s in out if s != value]


def _ddmin_seq(data: list[Any], interesting: Callable[[list[Any]], bool]) -> list[Any]:
    data = list(data)
    if not data:
        return data
    n = 2
    while len(data) >= 2:
        chunk = max(len(data) // n, 1)
        reduced = False
        start = 0
        while start < len(data):
            complement = data[:start] + data[start + chunk :]
            if complement != data and interesting(complement):
                data = complement
                n = max(n - 1, 2)
                reduced = True
                break
            start += chunk
        if not reduced:
            if n >= len(data):
                break
            n = min(n * 2, len(data))
    return data


def _shrink_container(value: Any, interesting: Callable[[Any], bool]) -> Any:
    if isinstance(value, list):
        shrunk = _ddmin_seq(value, interesting)
        # simplify elements
        changed = True
        while changed:
            changed = False
            for i, item in enumerate(list(shrunk)):
                candidates: list[Any]
                if isinstance(item, int):
                    candidates = _shrink_int(item)
                elif isinstance(item, str):
                    candidates = _shrink_str(item)
                elif isinstance(item, list):
                    def inner_ok(sub: list, _i=i, _base=list(shrunk)) -> bool:
                        trial = list(_base)
                        trial[_i] = sub
                        return interesting(trial)
                    nested = _shrink_container(item, inner_ok)
                    candidates = [nested] if nested != item else []
                else:
                    candidates = []
                for cand in candidates:
                    trial = list(shrunk)
                    trial[i] = cand
                    if interesting(trial):
                        shrunk = trial
                        changed = True
                        break
        return shrunk
    if isinstance(value, tuple):
        as_list = list(value)

        def as_tuple_ok(seq: list[Any]) -> bool:
            return interesting(tuple(seq))

        return tuple(_shrink_container(as_list, as_tuple_ok))
    if isinstance(value, str):
        current = value
        for cand in _shrink_str(current):
            if interesting(cand):
                current = cand
                break
        return current
    if isinstance(value, int):
        for cand in _shrink_int(value):
            if interesting(cand):
                return cand
    return value


def shrink_counterexample(
    *,
    solution: Callable,
    reference: Callable,
    args: tuple,
    kwargs: dict,
    expected: Any,
    actual: Any,
    error: str | None,
    original_size: int,
    timeout: float = 2.0,
    max_steps: int = 80,
) -> CounterExample:
    """Try to find a smaller input that still disagrees with the reference."""

    session = IsolatedSession(solution, timeout=timeout)
    steps = 0

    def still_fails(trial_args: tuple, trial_kwargs: dict) -> bool:
        nonlocal steps
        steps += 1
        if steps > max_steps:
            return False
        try:
            exp = reference(*trial_args, **trial_kwargs)
        except Exception:
            return False
        got = session.run(trial_args, trial_kwargs, timeout=timeout)
        if got.timed_out:
            return True
        if got.status == "error":
            return True
        return not values_equal(got.value, exp)

    try:
        current_args, current_kwargs = args, dict(kwargs)
        values = _get_values(current_args, current_kwargs)
        for idx, value in enumerate(values):
            def interesting(candidate: Any, _idx=idx) -> bool:
                t_args, t_kwargs = _replace_arg(current_args, current_kwargs, _idx, candidate)
                return still_fails(t_args, t_kwargs)

            shrunk = _shrink_container(value, interesting)
            current_args, current_kwargs = _replace_arg(current_args, current_kwargs, idx, shrunk)

        minimized = _payload_len(current_args, current_kwargs) < _payload_len(args, kwargs)
        try:
            new_expected = reference(*current_args, **current_kwargs)
        except Exception:
            new_expected = expected
        got = session.run(current_args, current_kwargs, timeout=timeout)
        new_actual = got.value if got.ok else None
        new_error = got.error if not got.ok else None
        return CounterExample(
            args=current_args,
            kwargs=current_kwargs,
            expected=new_expected,
            actual=new_actual if new_error is None else actual,
            error=new_error,
            original_size=original_size,
            minimized=minimized or (current_args, current_kwargs) != (args, kwargs),
        )
    finally:
        session.close()

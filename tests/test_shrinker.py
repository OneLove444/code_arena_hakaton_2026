from __future__ import annotations

from codearena.shrinker import shrink_counterexample


def reference(data: list[int]) -> list[int]:
    return sorted(data)


def drops_duplicates(data: list[int]) -> list[int]:
    return sorted(set(data))


def test_shrinks_duplicate_array():
    original = [7, 3, 7, 3, 9, 1, 7, 2]
    cx = shrink_counterexample(
        solution=drops_duplicates,
        reference=reference,
        args=(original,),
        kwargs={},
        expected=sorted(original),
        actual=sorted(set(original)),
        error=None,
        original_size=len(original),
        timeout=2.0,
    )
    payload = cx.args[0]
    assert isinstance(payload, list)
    assert len(payload) <= 3
    assert len(payload) != len(set(payload))
    assert cx.minimized
    assert sorted(payload) == cx.expected
    assert sorted(set(payload)) == cx.actual

from __future__ import annotations

import random

from codearena.generator import generate_args, generate_cases
from codearena.registry import Task


def sort_ref(data: list[int]) -> list[int]:
    return sorted(data)


def two_lists(a: list[int], b: list[int]) -> list[int]:
    return sorted(a + b)


def test_seed_reproducible():
    rng1 = random.Random(7)
    rng2 = random.Random(7)
    a1, k1 = generate_args(sort_ref, 12, rng1)
    a2, k2 = generate_args(sort_ref, 12, rng2)
    assert a1 == a2 and k1 == k2


def test_list_size():
    rng = random.Random(1)
    args, _ = generate_args(sort_ref, 25, rng)
    assert len(args[0]) == 25
    assert all(isinstance(x, int) for x in args[0])


def test_unannotated_name_hint():
    def sorting(data):
        return sorted(data)

    rng = random.Random(0)
    args, _ = generate_args(sorting, 8, rng)
    assert isinstance(args[0], list)
    assert len(args[0]) == 8


def test_generate_cases_include_edges_and_expected():
    task = Task(name="sorting", func=sort_ref)
    cases = generate_cases(task, sizes=[5], seed=1, cases_per_size=2)
    assert any(c.tag == "edge" for c in cases)
    assert any(c.size == 5 for c in cases)
    for case in cases:
        assert case.expected == sorted(case.args[0])


def test_custom_generator():
    def gen(size, rng):
        return ([size] * size,), {}

    task = Task(name="sorting", func=sort_ref, generator=gen)
    cases = generate_cases(task, sizes=[3], seed=0, cases_per_size=1, include_edges=False)
    assert cases[0].args[0] == [3, 3, 3]


def test_two_parameters():
    rng = random.Random(2)
    args, kwargs = generate_args(two_lists, 4, rng)
    assert len(args) == 2
    assert len(args[0]) == 4 and len(args[1]) == 4

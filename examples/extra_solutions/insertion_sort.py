"""Discovered extra solution - used by Arena.discover()."""

from codearena import solution


@solution(task="sorting")
def insertion_sort(data: list[int]) -> list[int]:
    xs = list(data)
    for i in range(1, len(xs)):
        key = xs[i]
        j = i - 1
        while j >= 0 and xs[j] > key:
            xs[j + 1] = xs[j]
            j -= 1
        xs[j + 1] = key
    return xs

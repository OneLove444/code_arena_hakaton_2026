"""Five sorting implementations compete in CodeArena.

Run:  python examples/sorting_contest.py
"""

from __future__ import annotations

from codearena import Arena

arena = Arena()


@arena.task
def sorting(data: list[int]) -> list[int]:
    """Эталон: встроенная сортировка Timsort."""
    return sorted(data)


@arena.solution(task="sorting")
def merge_sort(data: list[int]) -> list[int]:
    """Правильная и относительно быстрая."""
    if len(data) <= 1:
        return list(data)
    mid = len(data) // 2
    left = merge_sort(data[:mid])
    right = merge_sort(data[mid:])
    return _merge(left, right)


def _merge(left: list[int], right: list[int]) -> list[int]:
    i = j = 0
    out: list[int] = []
    while i < len(left) and j < len(right):
        if left[i] <= right[j]:
            out.append(left[i])
            i += 1
        else:
            out.append(right[j])
            j += 1
    out.extend(left[i:])
    out.extend(right[j:])
    return out


@arena.solution(task="sorting")
def bubble_sort(data: list[int]) -> list[int]:
    """Правильная, но медленная O(n²)."""
    xs = list(data)
    n = len(xs)
    for i in range(n):
        swapped = False
        for j in range(0, n - i - 1):
            if xs[j] > xs[j + 1]:
                xs[j], xs[j + 1] = xs[j + 1], xs[j]
                swapped = True
        if not swapped:
            break
    return xs


@arena.solution(task="sorting")
def memory_hog_sort(data: list[int]) -> list[int]:
    """Правильная, но выделяет много лишней памяти."""
    padding = [list(data) for _ in range(80)]
    result = sorted(padding[-1])
    padding.append(result)
    return padding[-1]


@arena.solution(task="sorting")
def buggy_sort(data: list[int]) -> list[int]:
    """Неочевидная ошибка: теряются дубликаты."""
    return sorted(set(data))


@arena.solution(task="sorting")
def infinite_sort(data: list[int]) -> list[int]:
    """Зависает — процесс должен быть завершён по таймауту."""
    while True:
        pass
    return list(data)


if __name__ == "__main__":
    arena.run(
        task="sorting",
        sizes=[80, 200, 500],
        timeout=2.0,
        repeats=2,
        cases_per_size=2,
        seed=42,
        verbose=True,
    )
    arena.report()

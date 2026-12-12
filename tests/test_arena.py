from __future__ import annotations

from pathlib import Path

from codearena import Arena
from codearena.dashboard import render_html


def _ref(data: list[int]) -> list[int]:
    return sorted(data)


def _fast(data: list[int]) -> list[int]:
    return sorted(data)


def _slow(data: list[int]) -> list[int]:
    xs = list(data)
    for i in range(len(xs)):
        for j in range(0, len(xs) - i - 1):
            if xs[j] > xs[j + 1]:
                xs[j], xs[j + 1] = xs[j + 1], xs[j]
    return xs


def _buggy(data: list[int]) -> list[int]:
    return sorted(set(data))


def _hang(data: list[int]) -> list[int]:
    while True:
        pass


def test_full_contest(tmp_path):
    arena = Arena(storage_path=tmp_path / "h.db")
    arena.register_task(_ref, name="sorting")
    arena.register_solution(_fast, "sorting", name="fast")
    arena.register_solution(_slow, "sorting", name="slow")
    arena.register_solution(_buggy, "sorting", name="buggy")
    arena.register_solution(_hang, "sorting", name="hang")

    result = arena.run(
        task="sorting",
        sizes=[12, 24, 40],
        timeout=1.0,
        repeats=1,
        cases_per_size=1,
        seed=3,
        store=True,
        verbose=False,
    )
    by = {s.name: s for s in result.solutions}
    assert by["fast"].eligible and by["fast"].rank == 1
    assert by["slow"].eligible
    assert by["slow"].rank == 2
    assert not by["buggy"].eligible
    assert by["buggy"].counterexample is not None
    assert by["hang"].timeout
    assert by["hang"].rank is None
    assert by["fast"].complexity is not None or by["slow"].complexity is not None

    html = render_html(result)
    assert "fast" in html
    assert "CodeArena" in html
    path = arena.report(html=True, path=tmp_path / "r.html")
    assert path is not None and path.exists()


def test_discover(tmp_path):
    arena = Arena(storage_path=tmp_path / "h.db")
    arena.register_task(_ref, name="sorting")
    extra = Path(__file__).resolve().parents[1] / "examples" / "extra_solutions"
    found = arena.discover(extra)
    assert found >= 1
    names = [s.name for s in arena.solutions["sorting"]]
    assert "insertion_sort" in names

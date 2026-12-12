from __future__ import annotations

from codearena.dashboard import render_console, render_html
from codearena.ranking import apply_ranking
from codearena.registry import CounterExample, ProfilePoint, RunResult, SolutionResult


def test_html_and_console_render():
    result = RunResult(
        task="sorting",
        sizes=[10, 20],
        seed=1,
        timeout=1,
        repeats=1,
        solutions=[
            SolutionResult(
                name="ok_algo",
                passed=5,
                total=5,
                eligible=True,
                profile=[
                    ProfilePoint(size=10, time_ms=1.5, memory_kb=12.0),
                    ProfilePoint(size=20, time_ms=3.0, memory_kb=14.0),
                ],
                complexity="O(n)",
            ),
            SolutionResult(
                name="bad_algo",
                passed=3,
                total=5,
                eligible=False,
                counterexample=CounterExample(
                    args=([2, 1, 2],),
                    kwargs={},
                    expected=[1, 2, 2],
                    actual=[1, 2],
                    error=None,
                    original_size=8,
                    minimized=True,
                ),
            ),
        ],
        weights={"time": 0.7, "memory": 0.3},
    )
    apply_ranking(result)
    html = render_html(result)
    assert "{{" not in html
    assert "ok_algo" in html
    assert "Минимизированный контрпример" in html
    text = render_console(result)
    assert "ok_algo" in text
    assert "bad_algo" in text

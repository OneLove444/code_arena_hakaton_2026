"""HTML report and a tiny local HTTP viewer."""

from __future__ import annotations

from pathlib import Path

from .registry import RunResult


def _fmt_num(value: float | None, suffix: str = "") -> str:
    if value is None:
        return "н/д"
    if value == float("inf"):
        return "∞"
    if value >= 100:
        return f"{value:.0f}{suffix}"
    if value >= 10:
        return f"{value:.1f}{suffix}"
    return f"{value:.2f}{suffix}"


def render_console(result: RunResult) -> str:
    rows = []
    header = (
        f"{'Решение':<22} {'Тесты':>10} {'Время':>12} {'Память':>12} {'Сложность':<12} {'Место':>6}"
    )
    rows.append(header)
    rows.append("-" * len(header))
    for sol in result.solutions:
        place = str(sol.rank) if sol.rank is not None else "н/д"
        time_s = _fmt_num(sol.median_time_ms, " мс")
        mem_s = _fmt_num(sol.peak_memory_kb, " КБ")
        cx = sol.complexity or "н/д"
        rows.append(
            f"{sol.name:<22} {sol.tests_label:>10} {time_s:>12} {mem_s:>12} {cx:<12} {place:>6}"
        )
        if sol.status and not sol.eligible:
            rows.append(f"  {sol.status.value}")
        if sol.counterexample:
            for line in sol.counterexample.format().splitlines():
                rows.append(f"  {line}")
        if sol.timeout:
            rows.append("  ⚠ решение превысило лимит времени (возможен бесконечный цикл)")
    rows.append("")
    rows.append(
        f"Веса: time={result.weights.get('time', 0):.2f}  "
        f"memory={result.weights.get('memory', 0):.2f}  "
        f"seed={result.seed}"
    )
    return "\n".join(rows)


def render_html(result: RunResult) -> str:
    from .reporting.web import render_report

    return render_report(result)


def save_html(result: RunResult, path: str | Path | None = None) -> Path:
    target = Path(path) if path else Path("reports") / (Path(result.task).name + ".html")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render_html(result), encoding="utf-8")
    return target


def serve(result: RunResult, host: str = "127.0.0.1", port: int = 8000, *, storage=None) -> None:
    from .reporting.web import create_app

    create_app(initial=result, storage=storage).run(host=host, port=port, threaded=False)

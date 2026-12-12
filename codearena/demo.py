"""Offline sorting dashboard. No algorithms are executed."""

from html import escape
from pathlib import Path

from .common.enums import Status
from .common.models import (
    BenchmarkResult, CheckResult, ComplexityEstimate, ExecutionResult, Experiment, RunConfig, TestCase,
)


def mock_experiment() -> Experiment:
    case = TestCase("dup", ([2, 1, 2],), {}, "duplicates", 3, 42)
    demo = Experiment("demo", "sorting", RunConfig(tests=1, sizes=(1000,), seed=42), [case])
    for name, ms, kb, model in [
        ("Merge Sort", 4, 128, "O(n log n)"),
        ("Quick Sort", 7, 48, "O(n log n)"),
        ("Bubble Sort", 95, 16, "O(n²)"),
    ]:
        result = ExecutionResult(case.id, name, Status.SUCCESS, [1, 2, 2])
        demo.checks.append(CheckResult(result, result.status, [1, 2, 2]))
        demo.benchmarks.append(BenchmarkResult(name, 1000, "random", ms / 1000, kb * 1024, 5))
        demo.estimates.append(ComplexityEstimate(name, "random", model, 0.01))
    for name, status, output in [
        ("Broken Sort", Status.WRONG_ANSWER, [1, 2]),
        ("Infinite Sort", Status.TIME_LIMIT_EXCEEDED, None),
        ("Random Sort", Status.NON_DETERMINISTIC, None),
    ]:
        result = ExecutionResult(case.id, name, status, output)
        demo.checks.append(CheckResult(result, status, [1, 2, 2]))
    demo.counterexamples["Broken Sort"] = case
    return demo


class MockDashboard:
    def render(self, experiment: Experiment) -> str:
        models = {e.solution_id: e.model for e in experiment.estimates}
        rows = "".join(
            f"<tr><td>{escape(b.solution_id)}</td><td>{escape(models[b.solution_id])}</td>"
            f"<td><meter max='100' value='{b.median_time * 1000}'></meter> "
            f"{b.median_time * 1000:g} мс</td><td>{b.peak_memory // 1024} КиБ</td></tr>"
            for b in experiment.benchmarks
        )
        issues = []
        for check in experiment.checks:
            if check.status == Status.SUCCESS:
                continue
            name = check.execution.solution_id
            case = experiment.counterexamples.get(name)
            detail = ""
            if case:
                detail = escape(
                    f"Вход {case.args[0]} · Ожидалось {check.expected} · Получено {check.execution.output}"
                )
            opened = " open" if detail else ""
            issues.append(f"<details{opened}><summary>{escape(name)} · "
                          f"{check.status.value}</summary>{detail or 'Стабильный результат не получен.'}</details>")
        return f"""<!doctype html>
<html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>CodeArena · Демо</title>
<style>
body{{background:#f2f5fa;color:#172541;font:16px/1.6 system-ui;margin:6vh auto;padding:0 4%;max-width:880px}}
section{{background:white;border:1px solid #dce3ee;padding:1em 4%;border-radius:16px;overflow:auto}}
table{{width:100%;text-align:left;white-space:nowrap}}td,th,details{{padding:12px;border-bottom:1px solid #eee}}
summary{{cursor:pointer;color:#a23821;font-weight:600}}b{{color:#3055b4}}meter{{width:7em}}
</style>
<b>CodeArena / Демо · Все данные вымышлены</b>
<h1>{escape(experiment.task)}</h1>
<section><h2>Случайные массивы · 1 000 элементов</h2>
<table><tr><th>Решение</th><th>Оценка</th><th>Медиана за 5 запусков</th><th>Пик памяти</th></tr>
{rows}</table><h2>Ошибки решений</h2>{''.join(issues)}</section></html>"""


if __name__ == "__main__":
    path = Path("demo.html")
    path.write_text(MockDashboard().render(mock_experiment()), encoding="utf-8")
    print(path.resolve())

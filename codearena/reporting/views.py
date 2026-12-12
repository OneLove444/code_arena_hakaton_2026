from collections import defaultdict

from ..common.enums import Status
from ..ranking import TimeMetric, apply_ranking
from .adapter import as_run, read_experiment


def experiment_of(run):
    if run and run.extra.get("experiment"):
        return read_experiment(run.extra["experiment"])
    return None


def checks_by_category(experiment):
    if not experiment:
        return {}
    categories = {case.id: case.category for case in experiment.cases}
    stats = defaultdict(lambda: defaultdict(list))
    for check in experiment.checks:
        category = categories.get(check.execution.test_id, "other")
        stats[category][check.execution.solution_id].append(check.status)
    return {
        category: {
            name: f"{values.count(Status.SUCCESS)}/{len(values) - values.count(Status.SKIPPED)}"
            + (f" · пропущено {values.count(Status.SKIPPED)}" if Status.SKIPPED in values else "")
            for name, values in rows.items()
        }
        for category, rows in sorted(stats.items())
    }


def filtered(run, experiment, category):
    if not category and not run.extra.get("category"):
        return run
    view = as_run(experiment, category)
    view.timestamp = run.timestamp
    view.extra["category"] = category
    return apply_ranking(view, run.weights)


def compare(previous, current, category):
    old = experiment_of(previous)
    new = experiment_of(current)
    if previous.task != current.task:
        raise ValueError("Разные задачи")
    if not old or not new or not old.benchmark_cases or not new.benchmark_cases:
        return [], "Нет данных о входах для замеров. Сравнение недоступно."
    if (
        old.config != new.config
        or old.cases != new.cases
        or old.benchmark_cases != new.benchmark_cases
    ):
        return [], "Различаются параметры или входные данные. Сравнение недоступно."
    before = {s.name: s for s in filtered(previous, old, category).solutions}
    after = {s.name: s for s in current.solutions}
    rows = []
    for name in sorted(before.keys() | after.keys()):
        a, b = before.get(name), after.get(name)
        row = {"name": name, "before": a, "after": b}
        if a and b and a.eligible and b.eligible:
            row["time"] = change(TimeMetric().compute(a), TimeMetric().compute(b))
            row["memory"] = change(a.peak_memory_kb, b.peak_memory_kb)
        rows.append(row)
    return rows, None


def change(before, after):
    if before == after:
        return "0%"
    if before == 0:
        return f"0 → {after:.4g}"
    return f"{after / before - 1:+.1%}"

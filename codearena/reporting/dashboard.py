from ..common.models import Experiment
from ..dashboard import render_html, serve
from ..ranking import TimeMetric
from .adapter import as_run, schema


class Dashboard:
    def render(self, experiment: Experiment) -> str:
        return render_html(as_run(experiment))

    def serve(self, experiment: Experiment, port: int = 8000) -> None:
        serve(as_run(experiment), port=port)


class JsonReporter:
    def render(self, experiment: Experiment) -> str:
        return schema.dump_json(experiment, indent=2, fallback=repr).decode()


class Explainer:
    def explain(self, experiment: Experiment) -> list[str]:
        return explain_run(as_run(experiment))


def explain_run(run):
    ranked = [s for s in run.solutions if s.eligible]
    if not ranked:
        return ["Нет решений, прошедших все проверки и замеры."]
    fastest = min(ranked, key=TimeMetric().compute)
    leanest = min(ranked, key=lambda s: s.peak_memory_kb)
    return [
        f"Минимальное время на самом большом входе у {fastest.name} ({TimeMetric().compute(fastest):.4g} мс).",
        f"Меньше всего памяти потребовалось {leanest.name} ({leanest.peak_memory_kb:.4g} КиБ).",
    ]

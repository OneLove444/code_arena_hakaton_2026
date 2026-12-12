from ..common.models import Experiment
from ..dashboard import render_html, serve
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
        return [f"{s.name}: {s.error}" for s in as_run(experiment).solutions if s.error]

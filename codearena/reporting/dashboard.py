from ..common.models import Experiment


class Dashboard:
    def render(self, experiment: Experiment) -> str:
        raise NotImplementedError

    def serve(self, experiment: Experiment, port: int = 8000) -> None:
        raise NotImplementedError


class JsonReporter:
    def render(self, experiment: Experiment) -> str:
        raise NotImplementedError


class Explainer:
    def explain(self, experiment: Experiment) -> list[str]:
        raise NotImplementedError

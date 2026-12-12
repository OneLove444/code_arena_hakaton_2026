from ..common.models import Experiment
from ..core.plugins import Metric


class Ranking:
    def rank(self, experiment: Experiment, metric: Metric) -> list[str]:
        raise NotImplementedError

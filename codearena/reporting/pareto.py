from ..common.models import Experiment


class ParetoAnalyzer:
    def front(self, experiment: Experiment, size: int, category: str) -> set[str]:
        raise NotImplementedError

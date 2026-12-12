from ..common.models import Experiment


class RegressionDetector:
    def compare(self, previous: Experiment, current: Experiment) -> list[str]:
        raise NotImplementedError

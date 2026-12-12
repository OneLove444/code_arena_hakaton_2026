from pathlib import Path

from ..common.models import Experiment


class SQLiteStorage:
    def __init__(self, path: Path) -> None:
        raise NotImplementedError

    def save(self, experiment: Experiment) -> None:
        raise NotImplementedError

    def load(self, experiment_id: str) -> Experiment:
        raise NotImplementedError

    def history(self, task: str) -> list[Experiment]:
        raise NotImplementedError

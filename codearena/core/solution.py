from __future__ import annotations

from dataclasses import dataclass, field

from ..common.models import Algorithm


@dataclass
class Solution:
    """Canonical solution. `name`/`func`/`task_name` alias `id`/`function`/`task`."""

    id: str = ""
    task: str = ""
    function: Algorithm | None = None
    name: str = ""
    func: Algorithm | None = field(default=None, repr=False, compare=False)
    task_name: str = ""

    def __post_init__(self) -> None:
        if not self.id:
            self.id = self.name
        if not self.name:
            self.name = self.id
        if self.function is None:
            self.function = self.func
        if self.func is None:
            self.func = self.function
        if not self.task:
            self.task = self.task_name
        if not self.task_name:
            self.task_name = self.task
        if not self.id or self.function is None:
            raise TypeError("Solution requires an id/name and a function")

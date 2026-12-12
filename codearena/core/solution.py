from dataclasses import dataclass

from ..common.models import Algorithm


@dataclass
class Solution:
    id: str
    task: str
    function: Algorithm

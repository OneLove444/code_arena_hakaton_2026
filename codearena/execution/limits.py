from ..common.models import RunConfig


class ResourceLimits:
    def apply(self, config: RunConfig) -> None:
        raise NotImplementedError

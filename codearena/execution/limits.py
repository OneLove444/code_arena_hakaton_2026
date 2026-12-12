import sys

from ..common.models import RunConfig


class ResourceLimits:
    @staticmethod
    def validate(config: RunConfig) -> None:
        if config.memory_limit is None:
            return
        if config.memory_limit <= 0:
            raise ValueError("memory_limit must be positive (bytes)")
        if sys.platform != "linux":
            raise ValueError("memory_limit requires Linux")

    def apply(self, config: RunConfig) -> None:
        self.validate(config)
        if config.memory_limit is None:
            return
        import resource

        soft, hard = resource.getrlimit(resource.RLIMIT_AS)
        limits = [config.memory_limit]
        limits.extend(limit for limit in (soft, hard) if limit != resource.RLIM_INFINITY)
        resource.setrlimit(resource.RLIMIT_AS, (min(limits), hard))

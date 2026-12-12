class ArenaError(Exception):
    """Base error for framework failures."""


class RegistrationError(ArenaError):
    """Duplicate name or incompatible signature."""


class ExecutionError(ArenaError):
    """Worker infrastructure failure. Solution failures use Status."""


class InvalidReferenceError(ArenaError):
    """The reference failed; the contest result is not valid."""

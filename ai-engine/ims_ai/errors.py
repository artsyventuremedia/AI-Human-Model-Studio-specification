class EngineError(Exception):
    """Base class for engine errors."""


class EngineUnavailable(EngineError):
    """The engine cannot run this work here: no usable device, missing/unlicensed weights, missing packages.

    Workers report this as status=unavailable (never as a successful generation)."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class LicenseError(EngineUnavailable):
    """A model entry is not approved for (commercial) deployment."""


class BlockedOutput(EngineError):
    """All outputs were rejected by the safety classifier."""


class Cancelled(EngineError):
    """The job was cancelled while running."""


class InvalidInput(EngineError):
    """Bad job input (missing mask, unreadable image...). Not retryable."""

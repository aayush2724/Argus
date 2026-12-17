"""Runtime errors (separate module so identity and sandbox can share them)."""


class SandboxError(Exception):
    """The bounded runtime is unavailable or could not prove its own state."""


class PlacementError(SandboxError):
    """A started unit could not be positively identified; it was stopped by exact name."""

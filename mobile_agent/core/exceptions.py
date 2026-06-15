"""Project-specific exceptions."""


class MobileAgentError(Exception):
    """Base exception for the mobile agent."""


class ADBError(MobileAgentError):
    """Raised when an ADB command fails."""


class DeviceNotFoundError(ADBError):
    """Raised when no matching Android device is available."""


class ObservationError(MobileAgentError):
    """Raised when an observation cannot be collected."""


class ActionValidationError(MobileAgentError):
    """Raised when an action JSON does not satisfy the action protocol."""

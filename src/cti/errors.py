"""Domain exceptions for CTI validation, ingestion, and persistence."""


class CTIError(Exception):
    """Base exception for expected CTI application errors."""


class DuplicateRecordConflict(CTIError):
    """Raised when one source event ID is reused for different content."""


class PersistenceError(CTIError):
    """Raised when a CTI database operation fails."""


class MissingTokenIdentity(CTIError):
    """Raised when an event refers to a token not registered for its source."""
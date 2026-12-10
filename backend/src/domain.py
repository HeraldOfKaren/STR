from datetime import UTC, datetime
from enum import StrEnum


class CommitmentType(StrEnum):
    FIXED = "FIXED"
    FLEXIBLE = "FLEXIBLE"


class Importance(StrEnum):
    LOW = "LOW"
    NORMAL = "NORMAL"
    HIGH = "HIGH"


class CommitmentStatus(StrEnum):
    OPEN = "OPEN"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class SourceType(StrEnum):
    MANUAL = "MANUAL"
    NOTE = "NOTE"
    EMAIL = "EMAIL"


class Frequency(StrEnum):
    DAILY = "DAILY"
    WEEKLY = "WEEKLY"
    MONTHLY = "MONTHLY"
    QUARTERLY = "QUARTERLY"


def utc_now() -> datetime:
    return datetime.now(UTC)


class NotFound(Exception):
    pass


class InvalidChange(Exception):
    pass


class InvalidInput(Exception):
    pass

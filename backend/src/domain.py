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
    OBE = "OBE"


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


def remaining_effort(estimated_minutes: int, percent_complete: int) -> int:
    return (estimated_minutes * (100 - percent_complete) + 99) // 100


class NotFound(Exception):
    pass


class InvalidChange(Exception):
    pass


class InvalidInput(Exception):
    pass

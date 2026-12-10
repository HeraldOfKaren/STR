from calendar import monthrange
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from ..domain import CommitmentType, Frequency
from ..models import Recurrence
from ..repositories.ready_room import ReadyRoomRepository

LOOKAHEAD_DAYS = 30


def occurrence_dates(anchor: date, frequency: Frequency, first: date) -> Iterator[date]:
    for offset in range(LOOKAHEAD_DAYS):
        day = first + timedelta(days=offset)
        if day < anchor:
            continue
        if frequency == Frequency.DAILY:
            yield day
        elif frequency == Frequency.WEEKLY:
            if day.weekday() == anchor.weekday():
                yield day
        else:
            months = (day.year - anchor.year) * 12 + day.month - anchor.month
            interval = 3 if frequency == Frequency.QUARTERLY else 1
            if months % interval == 0 and day.day == min(
                anchor.day, monthrange(day.year, day.month)[1]
            ):
                yield day


def generate_occurrences(
    repository: ReadyRoomRepository,
    recurrence: Recurrence,
    now: datetime,
    zone: ZoneInfo,
) -> int:
    if not recurrence.active:
        return 0

    first = now.astimezone(zone).date()
    last = first + timedelta(days=LOOKAHEAD_DAYS - 1)
    existing = repository.occurrence_dates(recurrence.id, first, last)
    generated = 0
    for day in occurrence_dates(recurrence.anchor_date, recurrence.frequency, first):
        if day in existing:
            continue
        at = datetime.combine(day, recurrence.local_time, zone).astimezone(UTC)
        if recurrence.commitment_type == CommitmentType.FIXED:
            assert recurrence.duration_minutes is not None
            timing = {"start_at": at, "end_at": at + timedelta(minutes=recurrence.duration_minutes)}
        else:
            timing = {"due_at": at, "estimated_effort_minutes": recurrence.estimated_effort_minutes}
        generated += repository.add_occurrence(
            recurrence_id=recurrence.id,
            occurrence_date=day,
            title=recurrence.title,
            description=recurrence.description,
            commitment_type=recurrence.commitment_type,
            importance=recurrence.importance,
            created_at=now,
            updated_at=now,
            **timing,
        )
    return generated

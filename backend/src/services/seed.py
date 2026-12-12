from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from ..domain import CommitmentStatus, CommitmentType, Frequency, Importance, SourceType
from ..models import Capture, Commitment, Recurrence
from ..repositories.ready_room import ReadyRoomRepository


def first_friday_after(today: date) -> date:
    return today + timedelta(days=(4 - today.weekday()) % 7 or 7)


def seed_workload(
    repository: ReadyRoomRepository, now: datetime, zone: ZoneInfo, *, friday: date | None = None
) -> None:
    today = now.astimezone(zone).date()
    if friday is None:
        # Startup keeps the existing dates relative to the day the database was initialized.
        reference = today
        monday = today + timedelta(days=(0 - today.weekday()) % 7)
        friday = first_friday_after(today)
    else:
        reference = monday = friday - timedelta(days=4)

    for recurrence in (
        Recurrence(
            title="Monday morning brief",
            commitment_type=CommitmentType.FIXED,
            importance=Importance.HIGH,
            frequency=Frequency.WEEKLY,
            anchor_date=monday,
            local_time=time(8, 30),
            duration_minutes=45,
        ),
        Recurrence(
            title="Friday status roll-up",
            commitment_type=CommitmentType.FLEXIBLE,
            importance=Importance.NORMAL,
            frequency=Frequency.WEEKLY,
            anchor_date=friday,
            local_time=time(15),
            estimated_effort_minutes=45,
        ),
        Recurrence(
            title="Quarterly currency paperwork",
            commitment_type=CommitmentType.FLEXIBLE,
            importance=Importance.NORMAL,
            frequency=Frequency.QUARTERLY,
            anchor_date=reference + timedelta(days=12),
            local_time=time(16),
            estimated_effort_minutes=90,
        ),
    ):
        recurrence.created_at = recurrence.updated_at = now
        repository.add(recurrence)

    email = repository.add(
        Capture(
            source_type=SourceType.EMAIL,
            source_text="Fictional admin email: Please check the maintenance documentation for missing initials and sign off on the form.",
            created_at=now,
        )
    )
    note = repository.add(
        Capture(
            source_type=SourceType.NOTE,
            source_text="Reminder: call the machine shop about the tow bar.",
            created_at=now,
        )
    )

    def at(day_offset: int, hour: int) -> datetime:
        return datetime.combine(
            reference + timedelta(days=day_offset), time(hour), zone
        ).astimezone(UTC)

    for commitment in (
        Commitment(
            title="Prepare the Friday administrative report",
            commitment_type=CommitmentType.FLEXIBLE,
            description="Review fictional office records and summarize the administrative backlog.",
            importance=Importance.HIGH,
            estimated_effort_minutes=240,
            due_at=datetime.combine(friday, time(9), zone).astimezone(UTC),
        ),
        Commitment(
            title="Maintenance documentation sign-off",
            commitment_type=CommitmentType.FLEXIBLE,
            importance=Importance.HIGH,
            estimated_effort_minutes=80,
            due_at=at(2, 15),
            capture_id=email.id,
            percent_complete=35,
            status=CommitmentStatus.IN_PROGRESS,
            progress_updated_at=now,
        ),
        Commitment(
            title="File the signed maintenance form",
            commitment_type=CommitmentType.FLEXIBLE,
            importance=Importance.LOW,
            estimated_effort_minutes=20,
            capture_id=email.id,
        ),
        Commitment(
            title="Call the machine shop about the tow bar",
            commitment_type=CommitmentType.FLEXIBLE,
            importance=Importance.NORMAL,
            estimated_effort_minutes=20,
            capture_id=note.id,
            due_at=at(3, 12),
        ),
        Commitment(
            title="Administrative records appointment",
            commitment_type=CommitmentType.FIXED,
            importance=Importance.NORMAL,
            start_at=at(1, 10),
            end_at=at(1, 11),
        ),
        Commitment(
            title="Office paperwork review appointment",
            commitment_type=CommitmentType.FIXED,
            importance=Importance.LOW,
            start_at=at(4, 14),
            end_at=at(4, 15),
        ),
    ):
        commitment.created_at = commitment.updated_at = now
        repository.add(commitment)

    for days_ago, title in (
        (3, "Filed the prior office summary"),
        (7, "Reviewed the desk-reference checklist"),
        (12, "Updated the administrative contact sheet"),
    ):
        completed = at(-days_ago, 14)
        repository.add(
            Commitment(
                title=title,
                commitment_type=CommitmentType.FLEXIBLE,
                importance=Importance.NORMAL,
                estimated_effort_minutes=30,
                due_at=completed,
                percent_complete=100,
                status=CommitmentStatus.COMPLETED,
                completed_at=completed,
                progress_updated_at=completed,
                created_at=completed - timedelta(days=1),
                updated_at=completed,
            )
        )

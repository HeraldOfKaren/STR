from datetime import UTC, date, datetime, time

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

from .database.base import Base
from .domain import (
    CommitmentStatus,
    CommitmentType,
    Frequency,
    Importance,
    SourceType,
    remaining_effort,
    utc_now,
)


class DemoCounter(Base):
    __tablename__ = "demo_counter"
    __table_args__ = (CheckConstraint("value >= 0", name="ck_demo_counter_value_nonnegative"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    value: Mapped[int] = mapped_column(default=0, server_default=text("0"))


class UTCDateTime(TypeDecorator[datetime]):
    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.utcoffset() is None:
            raise ValueError("A timezone offset is required")
        return value.astimezone(UTC).replace(tzinfo=None)

    def process_result_value(self, value, dialect):
        return None if value is None else value.replace(tzinfo=UTC)


class Capture(Base):
    __tablename__ = "captures"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_type: Mapped[SourceType] = mapped_column(
        Enum(SourceType, native_enum=False, create_constraint=True)
    )
    source_text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)


class Recurrence(Base):
    __tablename__ = "recurrences"
    __table_args__ = (
        CheckConstraint("length(trim(title)) BETWEEN 1 AND 200", name="ck_recurrence_title"),
        CheckConstraint(
            "(commitment_type = 'FIXED' AND duration_minutes IS NOT NULL AND duration_minutes > 0 "
            "AND estimated_effort_minutes IS NULL) OR "
            "(commitment_type = 'FLEXIBLE' AND duration_minutes IS NULL "
            "AND estimated_effort_minutes IS NOT NULL AND estimated_effort_minutes > 0)",
            name="ck_recurrence_shape",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str]
    description: Mapped[str | None] = mapped_column(Text)
    commitment_type: Mapped[CommitmentType] = mapped_column(
        Enum(CommitmentType, native_enum=False, create_constraint=True)
    )
    importance: Mapped[Importance] = mapped_column(
        Enum(Importance, native_enum=False, create_constraint=True)
    )
    estimated_effort_minutes: Mapped[int | None]
    frequency: Mapped[Frequency] = mapped_column(
        Enum(Frequency, native_enum=False, create_constraint=True)
    )
    anchor_date: Mapped[date]
    local_time: Mapped[time]
    duration_minutes: Mapped[int | None]
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)


class Commitment(Base):
    __tablename__ = "commitments"
    __table_args__ = (
        CheckConstraint("length(trim(title)) BETWEEN 1 AND 200", name="ck_commitment_title"),
        CheckConstraint("percent_complete BETWEEN 0 AND 100", name="ck_commitment_progress"),
        CheckConstraint(
            "estimated_effort_minutes IS NULL OR estimated_effort_minutes > 0",
            name="ck_commitment_positive_effort",
        ),
        CheckConstraint(
            "(commitment_type = 'FIXED' AND start_at IS NOT NULL AND end_at IS NOT NULL "
            "AND end_at > start_at AND due_at IS NULL) OR "
            "(commitment_type = 'FLEXIBLE' AND start_at IS NULL AND end_at IS NULL "
            "AND estimated_effort_minutes IS NOT NULL)",
            name="ck_commitment_shape",
        ),
        CheckConstraint(
            "(status = 'COMPLETED' AND percent_complete = 100 AND completed_at IS NOT NULL) OR "
            "(completed_at IS NULL AND ((status = 'OPEN' AND percent_complete = 0) OR "
            "(status = 'IN_PROGRESS' AND percent_complete BETWEEN 1 AND 99) OR "
            "(status IN ('CANCELLED', 'OBE') AND percent_complete < 100)))",
            name="ck_commitment_status_progress",
        ),
        CheckConstraint(
            "(recurrence_id IS NULL) = (occurrence_date IS NULL)",
            name="ck_commitment_occurrence_link",
        ),
        UniqueConstraint("recurrence_id", "occurrence_date", name="uq_commitment_occurrence"),
        Index("ix_commitments_status_type", "status", "commitment_type"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str]
    description: Mapped[str | None] = mapped_column(Text)
    commitment_type: Mapped[CommitmentType] = mapped_column(
        Enum(CommitmentType, native_enum=False, create_constraint=True)
    )
    start_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), index=True)
    end_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    due_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), index=True)
    estimated_effort_minutes: Mapped[int | None]
    percent_complete: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    progress_updated_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    last_user_update_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    importance: Mapped[Importance] = mapped_column(
        Enum(Importance, native_enum=False, create_constraint=True)
    )
    status: Mapped[CommitmentStatus] = mapped_column(
        Enum(CommitmentStatus, native_enum=False, create_constraint=True),
        default=CommitmentStatus.OPEN,
    )
    capture_id: Mapped[int | None] = mapped_column(ForeignKey("captures.id"), index=True)
    recurrence_id: Mapped[int | None] = mapped_column(ForeignKey("recurrences.id"))
    occurrence_date: Mapped[date | None]
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())

    @property
    def remaining_effort_minutes(self) -> int | None:
        if (
            self.commitment_type == CommitmentType.FLEXIBLE
            and self.estimated_effort_minutes is not None
        ):
            return remaining_effort(self.estimated_effort_minutes, self.percent_complete)
        return None


class Preferences(Base):
    __tablename__ = "preferences"
    __table_args__ = (
        CheckConstraint("id = 1", name="ck_preferences_single_user"),
        CheckConstraint("workday_start < workday_end", name="ck_preferences_workday"),
        CheckConstraint(
            "capacity_reserve_percent BETWEEN 0 AND 100", name="ck_preferences_reserve"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    display_name: Mapped[str] = mapped_column(default="Maverick")
    timezone: Mapped[str] = mapped_column(default="America/Denver")
    workday_start: Mapped[time] = mapped_column(default=time(8))
    workday_end: Mapped[time] = mapped_column(default=time(17))
    working_days: Mapped[list[int]] = mapped_column(JSON, default=lambda: [0, 1, 2, 3, 4])
    capacity_reserve_percent: Mapped[int] = mapped_column(default=20)
    demo_initialized: Mapped[bool] = mapped_column(default=False)

from datetime import UTC, date, datetime, time
from typing import Annotated, Literal, Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from .domain import CommitmentStatus, CommitmentType, Frequency, Importance, SourceType


def local_time(value: time) -> time:
    if value.tzinfo is not None:
        raise ValueError("Use a local time without a UTC offset")
    return value


def timezone_name(value: str) -> str:
    try:
        ZoneInfo(value)
    except (ValueError, ZoneInfoNotFoundError) as error:
        raise ValueError("Use a valid IANA timezone") from error
    return value


Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Minutes = Annotated[int, Field(gt=0, le=2_147_483_647)]
Percent = Annotated[int, Field(ge=0, le=100)]
LocalTime = Annotated[time, AfterValidator(local_time)]
Timestamp = Annotated[AwareDatetime, AfterValidator(lambda value: value.astimezone(UTC))]
Timezone = Annotated[str, AfterValidator(timezone_name)]
Weekdays = Annotated[list[Annotated[int, Field(ge=0, le=6)]], Field(min_length=1, max_length=7)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CommitmentFields(Input):
    title: Title | None = None
    description: str | None = None
    commitment_type: CommitmentType | None = None
    start_at: Timestamp | None = None
    end_at: Timestamp | None = None
    due_at: Timestamp | None = None
    estimated_effort_minutes: Minutes | None = None
    importance: Importance | None = None


class CommitmentPatch(CommitmentFields):
    capture_id: Annotated[int, Field(gt=0)] | None = None


class CommitmentDraft(CommitmentFields):
    title: Title
    commitment_type: CommitmentType
    importance: Importance = Importance.NORMAL

    @model_validator(mode="after")
    def validate_schedule(self) -> Self:
        if self.commitment_type == CommitmentType.FIXED:
            if self.start_at is None or self.end_at is None or self.end_at <= self.start_at:
                raise ValueError(
                    "Fixed commitments require start_at and end_at in chronological order"
                )
            if self.due_at is not None:
                raise ValueError("Use end_at for fixed commitments")
        else:
            if self.start_at is not None or self.end_at is not None:
                raise ValueError("Flexible commitments cannot have a fixed interval")
            if self.estimated_effort_minutes is None:
                raise ValueError("Flexible commitments require positive estimated effort")
        return self


class CommitmentCreate(CommitmentDraft):
    capture_id: Annotated[int, Field(gt=0)] | None = None


class CommitmentRead(CommitmentCreate):
    model_config = ConfigDict(from_attributes=True)

    id: int
    status: CommitmentStatus
    percent_complete: int
    progress_updated_at: datetime | None
    last_user_update_at: datetime | None
    recurrence_id: int | None
    occurrence_date: date | None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None
    remaining_effort_minutes: int | None


class CommitmentFilters(Input):
    status: CommitmentStatus | None = None
    commitment_type: CommitmentType | None = None
    search: Annotated[str, Field(max_length=200)] | None = None
    from_at: Timestamp | None = None
    to_at: Timestamp | None = None

    @model_validator(mode="after")
    def validate_interval(self) -> Self:
        if self.from_at is not None and self.to_at is not None and self.from_at > self.to_at:
            raise ValueError("from_at must be on or before to_at")
        return self


class ProgressUpdate(Input):
    percent_complete: Percent


class CaptureCreate(Input):
    source_type: SourceType
    source_text: str

    @field_validator("source_text")
    @classmethod
    def require_source_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Source text must not be empty")
        return value


class CaptureRead(CaptureCreate):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime


class RecurrencePatch(Input):
    title: Title | None = None
    description: str | None = None
    commitment_type: CommitmentType | None = None
    importance: Importance | None = None
    estimated_effort_minutes: Minutes | None = None
    frequency: Frequency | None = None
    anchor_date: date | None = None
    local_time: LocalTime | None = None
    duration_minutes: Minutes | None = None
    active: bool | None = None


class RecurrenceCreate(RecurrencePatch):
    title: Title
    commitment_type: CommitmentType
    importance: Importance = Importance.NORMAL
    frequency: Frequency
    anchor_date: date
    local_time: LocalTime
    active: bool = True

    @model_validator(mode="after")
    def validate_schedule(self) -> Self:
        if self.commitment_type == CommitmentType.FIXED:
            if self.duration_minutes is None or self.estimated_effort_minutes is not None:
                raise ValueError(
                    "Fixed recurrences require a duration and have no estimated effort"
                )
        elif self.estimated_effort_minutes is None or self.duration_minutes is not None:
            raise ValueError(
                "Flexible recurrences require estimated effort and have no fixed duration"
            )
        return self


class RecurrenceRead(RecurrenceCreate):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime


class GenerationRead(BaseModel):
    generated: int


class DemoResetRequest(Input):
    confirmation: Literal["reset-demo-data"]


class DemoResetRead(BaseModel):
    anchor_date: date
    commitments: int
    recurrences: int
    captures: int


class PreferencesPatch(Input):
    display_name: Title | None = None
    timezone: Timezone | None = None
    workday_start: LocalTime | None = None
    workday_end: LocalTime | None = None
    working_days: Weekdays | None = None
    capacity_reserve_percent: Percent | None = None


class PreferencesRead(PreferencesPatch):
    model_config = ConfigDict(from_attributes=True)

    display_name: Title
    timezone: Timezone
    workday_start: LocalTime
    workday_end: LocalTime
    working_days: Weekdays
    capacity_reserve_percent: Percent

    @model_validator(mode="after")
    def validate_workweek(self) -> Self:
        if self.workday_end <= self.workday_start:
            raise ValueError("Working day end must be later than the start")
        if len(set(self.working_days)) != len(self.working_days):
            raise ValueError("Working days must be unique")
        return self

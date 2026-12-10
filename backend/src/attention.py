from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

from .domain import CommitmentStatus, CommitmentType, Importance, remaining_effort

HORIZON_DAYS = 30
REVIEW_DAYS = 7
MINUTE_US = 60_000_000
IMPORTANCE_ORDER = {Importance.HIGH: 0, Importance.NORMAL: 1, Importance.LOW: 2}


class Attention(StrEnum):
    OVERDUE = "OVERDUE"
    AT_RISK = "AT_RISK"
    NEEDS_ATTENTION = "NEEDS_ATTENTION"
    MISSED = "MISSED"
    REVIEW = "REVIEW"
    SCHEDULED = "SCHEDULED"
    ON_HORIZON = "ON_HORIZON"
    UNDATED = "UNDATED"
    OUTSIDE_HORIZON = "OUTSIDE_HORIZON"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    OBE = "OBE"


TERMINAL = {CommitmentStatus.COMPLETED, CommitmentStatus.CANCELLED, CommitmentStatus.OBE}
DISPLAY_ORDER = {classification: index for index, classification in enumerate(Attention)}


@dataclass(frozen=True)
class WorkPreferences:
    timezone: str
    working_days: tuple[int, ...]
    workday_start: time
    workday_end: time
    capacity_reserve_percent: int


@dataclass(frozen=True)
class ScanCommitment:
    id: int
    title: str
    commitment_type: CommitmentType
    importance: Importance
    status: CommitmentStatus
    percent_complete: int
    created_at: datetime
    last_user_update_at: datetime | None = None
    start_at: datetime | None = None
    end_at: datetime | None = None
    due_at: datetime | None = None
    estimated_effort_minutes: int | None = None


@dataclass(frozen=True)
class Assessment:
    commitment_id: int
    title: str
    commitment_type: CommitmentType
    importance: Importance
    status: CommitmentStatus
    percent_complete: int
    classification: Attention
    explanation: str
    start_at: datetime | None = None
    end_at: datetime | None = None
    due_at: datetime | None = None
    attention_date: date | None = None
    recovery_start_date: date | None = None
    remaining_effort_minutes: int | None = None
    allocated_minutes: int | None = None
    unallocated_minutes: int | None = None
    ongoing: bool = False


@dataclass(frozen=True)
class DailyCapacity:
    date: date
    working_minutes: int
    fixed_occupied_minutes: int
    reserve_minutes: int
    available_minutes: int
    allocated_flexible_minutes: int
    unallocated_minutes: int


@dataclass(frozen=True)
class WorkloadTotals:
    working_minutes: int
    fixed_occupied_minutes: int
    reserve_minutes: int
    available_capacity_minutes: int
    allocated_flexible_minutes: int
    unallocated_capacity_minutes: int
    overdue_workload_minutes: int
    overdue_recovery_minutes: int
    overdue_shortfall_minutes: int
    undated_workload_minutes: int
    outside_horizon_workload_minutes: int
    dated_shortfall_minutes: int
    estimated_shortfall_minutes: int


@dataclass(frozen=True)
class ScanResult:
    as_of: datetime
    timezone: str
    horizon_start: date
    horizon_end: date
    capacity_reserve_percent: int
    daily_capacity: list[DailyCapacity]
    totals: WorkloadTotals
    counts: dict[Attention, int]
    high_priority_overdue_ids: list[int]
    assessments: list[Assessment]


@dataclass
class CapacitySlot:
    day: date
    end: datetime
    available_minutes: int
    unallocated_minutes: int


@dataclass
class WorkingDay:
    day: date
    working_minutes: int = 0
    fixed_occupied_minutes: int = 0
    reserve_minutes: int = 0
    slots: tuple[CapacitySlot, ...] = ()

    def summary(self) -> DailyCapacity:
        available = sum(slot.available_minutes for slot in self.slots)
        unallocated = sum(slot.unallocated_minutes for slot in self.slots)
        return DailyCapacity(
            self.day,
            self.working_minutes,
            self.fixed_occupied_minutes,
            self.reserve_minutes,
            available,
            available - unallocated,
            unallocated,
        )


def _utc(moment: datetime) -> datetime:
    if moment.utcoffset() is None:
        raise ValueError("Scan timestamps must include a UTC offset")
    return moment.astimezone(UTC)


def _normalized(item: ScanCommitment) -> ScanCommitment:
    return replace(
        item,
        **{
            field: _utc(value)
            for field in ("created_at", "last_user_update_at", "start_at", "end_at", "due_at")
            if (value := getattr(item, field)) is not None
        },
    )


def _duration_us(start: datetime, end: datetime) -> int:
    elapsed = end - start
    return (elapsed.days * 86400 + elapsed.seconds) * 1_000_000 + elapsed.microseconds


def _merge(intervals: Iterable[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
    merged: list[tuple[datetime, datetime]] = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            prior_start, prior_end = merged[-1]
            merged[-1] = (prior_start, max(end, prior_end))
        else:
            merged.append((start, end))
    return merged


def _working_day(
    day: date,
    as_of: datetime,
    preferences: WorkPreferences,
    zone: ZoneInfo,
    fixed: Sequence[tuple[datetime, datetime]],
    deadlines: Sequence[datetime],
) -> WorkingDay:
    if day.weekday() not in preferences.working_days:
        return WorkingDay(day)
    start = max(as_of, _utc(datetime.combine(day, preferences.workday_start, zone)))
    end = _utc(datetime.combine(day, preferences.workday_end, zone))
    if start >= end:
        return WorkingDay(day)

    occupied = _merge(
        (max(left, start), min(right, end)) for left, right in fixed if left < end and right > start
    )
    free_periods = []
    cursor = start
    for left, right in occupied:
        if cursor < left:
            free_periods.append((cursor, left))
        cursor = right
    if cursor < end:
        free_periods.append((cursor, end))

    free_us = 0
    rounded = 0
    slots = []
    for left, right in free_periods:
        cuts = sorted({due for due in deadlines if left < due < right}) + [right]
        for cut in cuts:
            free_us += _duration_us(left, cut)
            # Round cumulative reserved capacity once per prefix of the working day.
            # Additional deadline cuts cannot reduce total capacity through duplicate rounding.
            total = free_us * (100 - preferences.capacity_reserve_percent) // (100 * MINUTE_US)
            minutes = total - rounded
            if minutes:
                slots.append(CapacitySlot(day, cut, minutes, minutes))
            rounded = total
            left = cut
    return WorkingDay(
        day,
        _duration_us(start, end) // MINUTE_US,
        sum(_duration_us(left, right) for left, right in occupied) // MINUTE_US,
        free_us // MINUTE_US - rounded,
        tuple(slots),
    )


def _assessment(
    item: ScanCommitment, classification: Attention, explanation: str, **details
) -> Assessment:
    return Assessment(
        item.id,
        item.title,
        item.commitment_type,
        item.importance,
        item.status,
        item.percent_complete,
        classification,
        explanation,
        item.start_at,
        item.end_at,
        item.due_at,
        **details,
    )


def _allocate(
    minutes: int, slots: Iterable[CapacitySlot], cutoff: datetime
) -> tuple[int, date | None]:
    remaining = minutes
    first = None
    for slot in slots:
        if slot.end > cutoff or slot.unallocated_minutes == 0:
            continue
        allocated = min(remaining, slot.unallocated_minutes)
        slot.unallocated_minutes -= allocated
        remaining -= allocated
        first = slot.day if first is None else min(slot.day, first)
        if not remaining:
            break
    return remaining, first


def _fixed(item: ScanCommitment, as_of: datetime, horizon_limit: datetime) -> Assessment:
    assert item.start_at is not None and item.end_at is not None
    if item.end_at <= as_of:
        return _assessment(
            item, Attention.MISSED, "The scheduled interval ended without confirmed completion."
        )
    if item.start_at >= horizon_limit:
        return _assessment(
            item,
            Attention.OUTSIDE_HORIZON,
            "The scheduled start is outside the 30-day planning horizon.",
        )
    ongoing = item.start_at <= as_of
    explanation = (
        "The scheduled interval is underway." if ongoing else "A fixed appointment is scheduled."
    )
    return _assessment(item, Attention.SCHEDULED, explanation, ongoing=ongoing)


def _dated(item: ScanCommitment, slots: Sequence[CapacitySlot], today: date) -> Assessment:
    assert item.estimated_effort_minutes is not None and item.due_at is not None
    effort = remaining_effort(item.estimated_effort_minutes, item.percent_complete)
    shortfall, first = _allocate(effort, reversed(slots), item.due_at)
    allocated = effort - shortfall
    if shortfall:
        classification = Attention.AT_RISK
        explanation = (
            f"{allocated} of {effort} minutes fit before the deadline, leaving an estimated "
            f"{shortfall}-minute shortfall."
        )
    elif first == today:
        classification = Attention.NEEDS_ATTENTION
        explanation = f"{effort} minutes remain. The current estimate calls for work to begin or continue today."
    else:
        classification = Attention.ON_HORIZON
        explanation = (
            f"{effort} minutes remain. The current estimate places the first work on {first}."
        )
    return _assessment(
        item,
        classification,
        explanation,
        attention_date=first,
        remaining_effort_minutes=effort,
        allocated_minutes=allocated,
        unallocated_minutes=shortfall,
    )


def _overdue(
    item: ScanCommitment, slots: Sequence[CapacitySlot], horizon_limit: datetime
) -> Assessment:
    assert item.estimated_effort_minutes is not None
    effort = remaining_effort(item.estimated_effort_minutes, item.percent_complete)
    shortfall, first = _allocate(effort, slots, horizon_limit)
    recovered = effort - shortfall
    return _assessment(
        item,
        Attention.OVERDUE,
        f"The deadline has passed with {effort} minutes still outstanding. "
        f"The recovery estimate fits {recovered} minutes after future deadlines are allocated.",
        recovery_start_date=first,
        remaining_effort_minutes=effort,
        allocated_minutes=recovered,
        unallocated_minutes=shortfall,
    )


def _unallocated(item: ScanCommitment, today: date, zone: ZoneInfo) -> Assessment:
    assert item.estimated_effort_minutes is not None
    effort = remaining_effort(item.estimated_effort_minutes, item.percent_complete)
    if item.due_at is not None:
        return _assessment(
            item,
            Attention.OUTSIDE_HORIZON,
            "The deadline is outside the 30-day planning horizon.",
            remaining_effort_minutes=effort,
        )
    last_review = (item.last_user_update_at or item.created_at).astimezone(zone).date()
    age = (today - last_review).days
    if age >= REVIEW_DAYS:
        return _assessment(
            item,
            Attention.REVIEW,
            f"No deadline is specified. The last meaningful update was {age} calendar days ago.",
            remaining_effort_minutes=effort,
        )
    return _assessment(
        item,
        Attention.UNDATED,
        "No deadline is specified. This effort is tracked separately.",
        remaining_effort_minutes=effort,
    )


def _totals(days: list[DailyCapacity], assessments: list[Assessment]) -> WorkloadTotals:
    def minutes(classifications: set[Attention], field: str) -> int:
        return sum(
            getattr(item, field) or 0
            for item in assessments
            if item.classification in classifications
        )

    dated_shortfall = minutes({Attention.AT_RISK}, "unallocated_minutes")
    overdue_shortfall = minutes({Attention.OVERDUE}, "unallocated_minutes")
    return WorkloadTotals(
        working_minutes=sum(day.working_minutes for day in days),
        fixed_occupied_minutes=sum(day.fixed_occupied_minutes for day in days),
        reserve_minutes=sum(day.reserve_minutes for day in days),
        available_capacity_minutes=sum(day.available_minutes for day in days),
        allocated_flexible_minutes=sum(day.allocated_flexible_minutes for day in days),
        unallocated_capacity_minutes=sum(day.unallocated_minutes for day in days),
        overdue_workload_minutes=minutes({Attention.OVERDUE}, "remaining_effort_minutes"),
        overdue_recovery_minutes=minutes({Attention.OVERDUE}, "allocated_minutes"),
        overdue_shortfall_minutes=overdue_shortfall,
        undated_workload_minutes=minutes(
            {Attention.UNDATED, Attention.REVIEW}, "remaining_effort_minutes"
        ),
        outside_horizon_workload_minutes=minutes(
            {Attention.OUTSIDE_HORIZON}, "remaining_effort_minutes"
        ),
        dated_shortfall_minutes=dated_shortfall,
        estimated_shortfall_minutes=dated_shortfall + overdue_shortfall,
    )


def assess_workload(
    commitments: Sequence[ScanCommitment], preferences: WorkPreferences, as_of: datetime
) -> ScanResult:
    as_of = _utc(as_of)
    zone = ZoneInfo(preferences.timezone)
    today = as_of.astimezone(zone).date()
    tomorrow_limit = today + timedelta(days=HORIZON_DAYS)
    horizon_limit = _utc(datetime.combine(tomorrow_limit, time.min, zone))
    dated = []
    overdue = []
    fixed = []
    assessments = []
    for item in map(_normalized, commitments):
        if item.commitment_type == CommitmentType.FIXED and item.status not in (
            CommitmentStatus.CANCELLED,
            CommitmentStatus.OBE,
        ):
            assert item.start_at is not None and item.end_at is not None
            fixed.append((item.start_at, item.end_at))

        if item.status in TERMINAL:
            explanation = {
                CommitmentStatus.COMPLETED: "Completion has been confirmed.",
                CommitmentStatus.CANCELLED: "The commitment was cancelled.",
                CommitmentStatus.OBE: "The commitment was marked overcome by events.",
            }[item.status]
            assessments.append(_assessment(item, Attention(item.status.value), explanation))
        elif item.commitment_type == CommitmentType.FIXED:
            assessments.append(_fixed(item, as_of, horizon_limit))
        elif item.due_at is None or item.due_at >= horizon_limit:
            assessments.append(_unallocated(item, today, zone))
        elif item.due_at < as_of:
            overdue.append(item)
        else:
            dated.append(item)

    deadlines = [item.due_at for item in dated if item.due_at is not None]
    days = [
        _working_day(today + timedelta(days=offset), as_of, preferences, zone, fixed, deadlines)
        for offset in range(HORIZON_DAYS)
    ]
    slots = [slot for day in days for slot in day.slots]
    dated.sort(key=lambda item: (item.due_at, IMPORTANCE_ORDER[item.importance], item.id))
    overdue.sort(key=lambda item: (IMPORTANCE_ORDER[item.importance], item.due_at, item.id))
    assessments.extend(_dated(item, slots, today) for item in dated)
    assessments.extend(_overdue(item, slots, horizon_limit) for item in overdue)
    assessments.sort(
        key=lambda item: (
            DISPLAY_ORDER[item.classification],
            IMPORTANCE_ORDER[item.importance],
            item.due_at or item.start_at or horizon_limit,
            item.commitment_id,
        )
    )
    capacity = [day.summary() for day in days]
    counts = dict.fromkeys(Attention, 0)
    for item in assessments:
        counts[item.classification] += 1
    return ScanResult(
        as_of,
        preferences.timezone,
        today,
        tomorrow_limit - timedelta(days=1),
        preferences.capacity_reserve_percent,
        capacity,
        _totals(capacity, assessments),
        counts,
        [item.id for item in overdue if item.importance == Importance.HIGH],
        assessments,
    )

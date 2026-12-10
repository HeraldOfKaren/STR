from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta

from backend.src.attention import Attention, ScanCommitment, WorkPreferences, assess_workload
from backend.src.domain import CommitmentStatus, CommitmentType, Importance

MONDAY = datetime(2026, 12, 7, 8, tzinfo=UTC)
WEEK = WorkPreferences("UTC", (0, 1, 2, 3, 4), time(8), time(17), 20)


def flexible(identifier, minutes, due_at=None, **changes):
    item = ScanCommitment(
        identifier,
        f"Flexible {identifier}",
        CommitmentType.FLEXIBLE,
        Importance.NORMAL,
        CommitmentStatus.OPEN,
        0,
        MONDAY,
        estimated_effort_minutes=minutes,
        due_at=due_at,
    )
    return replace(item, **changes)


def fixed(identifier, start_at, end_at, **changes):
    item = ScanCommitment(
        identifier,
        f"Fixed {identifier}",
        CommitmentType.FIXED,
        Importance.NORMAL,
        CommitmentStatus.OPEN,
        0,
        MONDAY,
        start_at=start_at,
        end_at=end_at,
    )
    return replace(item, **changes)


def by_id(result):
    return {item.commitment_id: item for item in result.assessments}


def test_empty_workload_workdays_reserve_and_elapsed_time():
    result = assess_workload([], WEEK, MONDAY.replace(hour=12, minute=30))
    assert len(result.daily_capacity) == 30
    today, tomorrow, *_, saturday = result.daily_capacity[:6]
    assert (today.working_minutes, today.reserve_minutes, today.available_minutes) == (270, 54, 216)
    assert tomorrow.available_minutes == 432
    assert saturday.available_minutes == 0
    assert result.totals.unallocated_capacity_minutes == result.totals.available_capacity_minutes
    assert result.assessments == [] and result.totals.estimated_shortfall_minutes == 0


def test_merges_partial_and_multiday_fixed_intervals_and_respects_disposition():
    items = [
        fixed(
            1, MONDAY.replace(hour=7), MONDAY.replace(hour=12), status=CommitmentStatus.COMPLETED
        ),
        fixed(2, MONDAY.replace(hour=11), MONDAY.replace(hour=9) + timedelta(days=1)),
        fixed(
            3,
            MONDAY.replace(hour=9) + timedelta(days=1),
            MONDAY.replace(hour=11) + timedelta(days=1),
            status=CommitmentStatus.CANCELLED,
        ),
        fixed(
            4,
            MONDAY.replace(hour=9) + timedelta(days=1),
            MONDAY.replace(hour=11) + timedelta(days=1),
            status=CommitmentStatus.OBE,
        ),
        fixed(5, MONDAY - timedelta(hours=2), MONDAY - timedelta(hours=1)),
    ]
    result = assess_workload(items, WEEK, MONDAY.replace(hour=11))
    assert result.daily_capacity[0].available_minutes == 0
    assert result.daily_capacity[0].fixed_occupied_minutes == 360
    assert result.daily_capacity[1].fixed_occupied_minutes == 60
    assert result.daily_capacity[1].available_minutes == 384
    records = by_id(result)
    assert records[2].classification == Attention.SCHEDULED and records[2].ongoing
    assert records[5].classification == Attention.MISSED
    assert records[1].classification == Attention.COMPLETED
    assert records[3].classification == Attention.CANCELLED
    assert records[4].classification == Attention.OBE


def test_local_days_and_elapsed_time_across_spring_forward():
    spring = WorkPreferences("America/Denver", (6,), time(1), time(4), 0)
    result = assess_workload([], spring, datetime(2026, 3, 8, 6, 30, tzinfo=UTC))
    assert result.horizon_start == date(2026, 3, 7)
    assert result.horizon_end == date(2026, 4, 5)
    assert result.daily_capacity[0].available_minutes == 0
    assert result.daily_capacity[1].available_minutes == 120


def test_exact_deadlines_split_capacity_even_with_seconds_and_reserve():
    as_of = MONDAY.replace(second=30)
    items = [
        flexible(1, 10, MONDAY.replace(minute=3, second=15)),
        flexible(2, 10, MONDAY.replace(minute=5)),
        fixed(3, MONDAY.replace(minute=4), MONDAY.replace(minute=6)),
    ]
    result = assess_workload(items, WEEK, as_of)
    records = by_id(result)
    assert records[1].allocated_minutes == 2
    assert records[2].allocated_minutes == 0
    assert records[2].unallocated_minutes == 10
    assert result.daily_capacity[0].available_minutes == 430
    assert result.totals.dated_shortfall_minutes == 18


def test_priority_deadline_importance_id_and_no_double_allocation():
    prefs = replace(WEEK, capacity_reserve_percent=0, workday_end=time(10))
    items = [
        flexible(4, 30, MONDAY.replace(hour=10), importance=Importance.HIGH),
        flexible(3, 30, MONDAY.replace(hour=10), importance=Importance.HIGH),
        flexible(2, 30, MONDAY.replace(hour=10)),
        flexible(1, 45, MONDAY.replace(hour=9), importance=Importance.LOW),
    ]
    result = assess_workload(items, prefs, MONDAY)
    records = by_id(result)
    assert [records[i].allocated_minutes for i in (1, 3, 4, 2)] == [45, 30, 30, 15]
    assert records[1].classification == Attention.NEEDS_ATTENTION
    assert records[2].classification == Attention.AT_RISK
    assert result.daily_capacity[0].allocated_flexible_minutes == 120
    assert result == assess_workload(list(reversed(items)), prefs, MONDAY)


def test_workload_moves_attention_earlier_and_progress_is_confirmed_only():
    due = MONDAY.replace(hour=9) + timedelta(days=4)
    report = flexible(1, 240, due)
    initial = assess_workload([report], WEEK, MONDAY).assessments[0]
    busy_thursday = fixed(
        2, MONDAY.replace(hour=9) + timedelta(days=3), MONDAY.replace(hour=17) + timedelta(days=3)
    )
    shifted = by_id(assess_workload([report, busy_thursday], WEEK, MONDAY))[1]
    assert initial.attention_date == date(2026, 12, 10)
    assert shifted.attention_date == date(2026, 12, 9)
    assert (
        by_id(assess_workload([report, busy_thursday], WEEK, MONDAY + timedelta(days=2)))[
            1
        ].remaining_effort_minutes
        == 240
    )
    progress = replace(report, percent_complete=60, status=CommitmentStatus.IN_PROGRESS)
    updated = by_id(assess_workload([progress, busy_thursday], WEEK, MONDAY))[1]
    assert updated.remaining_effort_minutes == 96
    assert updated.attention_date == date(2026, 12, 10)


def test_overdue_recovery_follows_future_deadlines_and_uses_importance_then_age():
    prefs = replace(WEEK, working_days=(0,), capacity_reserve_percent=0, workday_end=time(9))
    items = [
        flexible(1, 30, MONDAY.replace(hour=9)),
        flexible(2, 100, MONDAY - timedelta(days=1), importance=Importance.HIGH),
        flexible(3, 180, MONDAY - timedelta(days=2), importance=Importance.HIGH),
        flexible(4, 60, MONDAY - timedelta(days=3), importance=Importance.LOW),
    ]
    result = assess_workload(items, prefs, MONDAY)
    records = by_id(result)
    assert records[1].allocated_minutes == 30
    assert result.high_priority_overdue_ids == [3, 2]
    assert records[3].recovery_start_date == MONDAY.date()
    assert [records[i].allocated_minutes for i in (3, 2, 4)] == [180, 90, 0]
    assert result.totals.overdue_workload_minutes == 340
    assert result.totals.overdue_shortfall_minutes == 70
    assert result.totals.estimated_shortfall_minutes == 70


def test_undated_reviews_outside_horizon_and_terminal_work_stay_separate():
    items = [
        flexible(1, 21, created_at=MONDAY - timedelta(days=7)),
        flexible(
            2,
            20,
            created_at=MONDAY - timedelta(days=15),
            last_user_update_at=MONDAY - timedelta(days=2),
        ),
        flexible(3, 9000, MONDAY.replace(hour=0) + timedelta(days=30)),
        flexible(
            4,
            15,
            MONDAY - timedelta(days=1),
            status=CommitmentStatus.COMPLETED,
            percent_complete=100,
        ),
        flexible(
            5,
            15,
            MONDAY - timedelta(days=1),
            status=CommitmentStatus.CANCELLED,
            percent_complete=30,
        ),
        flexible(
            6, 15, MONDAY - timedelta(days=1), status=CommitmentStatus.OBE, percent_complete=30
        ),
        fixed(7, MONDAY + timedelta(days=32), MONDAY + timedelta(days=33)),
    ]
    result = assess_workload(items, WEEK, MONDAY)
    records = by_id(result)
    assert [records[i].classification for i in range(1, 8)] == [
        Attention.REVIEW,
        Attention.UNDATED,
        Attention.OUTSIDE_HORIZON,
        Attention.COMPLETED,
        Attention.CANCELLED,
        Attention.OBE,
        Attention.OUTSIDE_HORIZON,
    ]
    assert result.totals.undated_workload_minutes == 41
    assert result.totals.outside_horizon_workload_minutes == 9000
    assert (
        result.totals.allocated_flexible_minutes == result.totals.estimated_shortfall_minutes == 0
    )
    assert records[1].due_at is None and records[1].allocated_minutes is None

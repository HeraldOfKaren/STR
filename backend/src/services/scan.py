from collections.abc import Callable
from datetime import datetime

from ..attention import ScanCommitment, ScanResult, WorkPreferences, assess_workload
from ..domain import utc_now
from .ready_room import ReadyRoomService


class ScanService:
    def __init__(
        self, ready_room: ReadyRoomService, clock: Callable[[], datetime] = utc_now
    ) -> None:
        self.ready_room = ready_room
        self.clock = clock

    def scan(self) -> ScanResult:
        as_of = self.clock()
        preferences, commitments = self.ready_room.scan_snapshot(as_of)
        inputs = [
            ScanCommitment(
                id=item.id,
                title=item.title,
                commitment_type=item.commitment_type,
                importance=item.importance,
                status=item.status,
                percent_complete=item.percent_complete,
                created_at=item.created_at,
                last_user_update_at=item.last_user_update_at or item.progress_updated_at,
                start_at=item.start_at,
                end_at=item.end_at,
                due_at=item.due_at,
                estimated_effort_minutes=item.estimated_effort_minutes,
            )
            for item in commitments
        ]
        workweek = WorkPreferences(
            preferences.timezone,
            tuple(preferences.working_days),
            preferences.workday_start,
            preferences.workday_end,
            preferences.capacity_reserve_percent,
        )
        return assess_workload(inputs, workweek, as_of)

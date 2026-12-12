from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from ..contracts import (
    CaptureCreate,
    CaptureRead,
    CommitmentCreate,
    CommitmentDraft,
    CommitmentFilters,
    CommitmentPatch,
    CommitmentRead,
    DemoResetRead,
    PreferencesPatch,
    PreferencesRead,
    RecurrenceCreate,
    RecurrencePatch,
    RecurrenceRead,
)
from ..domain import CommitmentStatus, InvalidChange, InvalidInput, NotFound, utc_now
from ..models import Capture, Commitment, Preferences, Recurrence
from ..repositories.ready_room import ReadyRoomRepository
from .recurrence import generate_occurrences
from .seed import first_friday_after, seed_workload


def merged_values(schema: type[BaseModel], record: object, patch: BaseModel) -> dict:
    values = {field: getattr(record, field) for field in schema.model_fields}
    values.update(patch.model_dump(exclude_unset=True))
    try:
        return schema.model_validate(values).model_dump()
    except ValidationError as error:
        raise InvalidInput("; ".join(problem["msg"] for problem in error.errors())) from error


class ReadyRoomService:
    def __init__(self, session: Session, clock: Callable[[], datetime] = utc_now) -> None:
        self.session = session
        self.repository = ReadyRoomRepository(session)
        self.clock = clock

    @contextmanager
    def _write(self) -> Iterator[Preferences]:
        with self.session.begin():
            yield self.repository.ensure_preferences()

    def _get[Record: (Capture, Commitment, Recurrence)](
        self, model: type[Record], record_id: int
    ) -> Record:
        record = self.repository.get(model, record_id)
        if record is None:
            raise NotFound(f"{model.__name__} {record_id} was not found")
        return record

    def _generate(self, preferences: Preferences, now: datetime) -> None:
        zone = ZoneInfo(preferences.timezone)
        for recurrence in self.repository.recurrences(active_only=True):
            generate_occurrences(self.repository, recurrence, now, zone)

    def initialize(self) -> None:
        with self._write() as preferences:
            now = self.clock()
            if not preferences.demo_initialized:
                if not self.repository.has_workload():
                    seed_workload(self.repository, now, ZoneInfo(preferences.timezone))
                preferences.demo_initialized = True
            self._generate(preferences, now)

    def reset_demo_workload(self) -> DemoResetRead:
        with self._write() as preferences:
            now = self.clock()
            zone = ZoneInfo(preferences.timezone)
            anchor = first_friday_after(now.astimezone(zone).date())
            cutoffs = self.repository.workload_cutoffs()
            # Insert the new seed before dropping old rows so SQLite assigns fresh IDs.
            seed_workload(self.repository, now, zone, friday=anchor)
            self.repository.remove_workload_through(cutoffs)
            preferences.demo_initialized = True
            self._generate(preferences, now)
            return DemoResetRead(anchor_date=anchor, **self.repository.workload_counts())

    def _validate_capture(self, capture_id: int | None) -> None:
        if capture_id is not None and self.repository.get(Capture, capture_id) is None:
            raise InvalidInput(f"Capture {capture_id} was not found")

    def create_commitment(self, data: CommitmentCreate) -> CommitmentRead:
        with self._write():
            self._validate_capture(data.capture_id)
            return self._add_commitment(data, data.capture_id, self.clock())

    def _add_commitment(
        self, data: CommitmentDraft, capture_id: int | None, now: datetime
    ) -> CommitmentRead:
        values = data.model_dump(include=set(CommitmentDraft.model_fields))
        commitment = self.repository.add(
            Commitment(**values, capture_id=capture_id, created_at=now, updated_at=now)
        )
        return CommitmentRead.model_validate(commitment)

    def confirm_capture(
        self, source: CaptureCreate, commitments: Sequence[CommitmentDraft]
    ) -> list[CommitmentRead]:
        with self._write():
            now = self.clock()
            capture = self._add_capture(source, now)
            return [self._add_commitment(item, capture.id, now) for item in commitments]

    def get_commitment(self, commitment_id: int) -> CommitmentRead:
        with self._write() as preferences:
            self._generate(preferences, self.clock())
            return CommitmentRead.model_validate(self._get(Commitment, commitment_id))

    def list_commitments(self, filters: CommitmentFilters) -> list[CommitmentRead]:
        with self._write() as preferences:
            self._generate(preferences, self.clock())
            return [
                CommitmentRead.model_validate(item) for item in self.repository.commitments(filters)
            ]

    def scan_snapshot(self, as_of: datetime) -> tuple[PreferencesRead, list[CommitmentRead]]:
        with self._write() as preferences:
            self._generate(preferences, as_of)
            return PreferencesRead.model_validate(preferences), [
                CommitmentRead.model_validate(item)
                for item in self.repository.commitments(CommitmentFilters())
            ]

    def edit_commitment(self, commitment_id: int, patch: CommitmentPatch) -> CommitmentRead:
        with self._write():
            item = self._get(Commitment, commitment_id)
            values = merged_values(CommitmentCreate, item, patch)
            self._validate_capture(values["capture_id"])
            if any(getattr(item, field) != value for field, value in values.items()):
                for field, value in values.items():
                    setattr(item, field, value)
                item.last_user_update_at = item.updated_at = self.clock()
            return CommitmentRead.model_validate(item)

    def update_progress(self, commitment_id: int, percent: int) -> CommitmentRead:
        if not 0 <= percent <= 100:
            raise InvalidInput("Progress must be between 0 and 100")
        with self._write():
            item = self._get(Commitment, commitment_id)
            if item.status == CommitmentStatus.COMPLETED and percent == 100:
                return CommitmentRead.model_validate(item)
            if item.status in (
                CommitmentStatus.CANCELLED,
                CommitmentStatus.COMPLETED,
                CommitmentStatus.OBE,
            ):
                raise InvalidChange("Progress cannot be changed on a closed commitment")
            now = self.clock()
            item.percent_complete = percent
            item.progress_updated_at = item.last_user_update_at = item.updated_at = now
            if percent == 100:
                item.status = CommitmentStatus.COMPLETED
                item.completed_at = now
            else:
                item.status = CommitmentStatus.IN_PROGRESS if percent else CommitmentStatus.OPEN
            return CommitmentRead.model_validate(item)

    def cancel_commitment(self, commitment_id: int) -> CommitmentRead:
        return self._close_commitment(commitment_id, CommitmentStatus.CANCELLED)

    def mark_commitment_obe(self, commitment_id: int) -> CommitmentRead:
        return self._close_commitment(commitment_id, CommitmentStatus.OBE)

    def _close_commitment(
        self, commitment_id: int, disposition: CommitmentStatus
    ) -> CommitmentRead:
        with self._write():
            item = self._get(Commitment, commitment_id)
            if item.status != disposition:
                if item.status not in (CommitmentStatus.OPEN, CommitmentStatus.IN_PROGRESS):
                    raise InvalidChange(
                        "A closed commitment cannot be given a different disposition"
                    )
                item.status = disposition
                item.last_user_update_at = item.updated_at = self.clock()
            return CommitmentRead.model_validate(item)

    def create_recurrence(self, data: RecurrenceCreate) -> RecurrenceRead:
        with self._write() as preferences:
            now = self.clock()
            record = self.repository.add(
                Recurrence(**data.model_dump(), created_at=now, updated_at=now)
            )
            generate_occurrences(self.repository, record, now, ZoneInfo(preferences.timezone))
            return RecurrenceRead.model_validate(record)

    def get_recurrence(self, recurrence_id: int) -> RecurrenceRead:
        with self._write() as preferences:
            record = self._get(Recurrence, recurrence_id)
            generate_occurrences(
                self.repository, record, self.clock(), ZoneInfo(preferences.timezone)
            )
            return RecurrenceRead.model_validate(record)

    def list_recurrences(self) -> list[RecurrenceRead]:
        with self._write() as preferences:
            self._generate(preferences, self.clock())
            return [RecurrenceRead.model_validate(item) for item in self.repository.recurrences()]

    def edit_recurrence(self, recurrence_id: int, patch: RecurrencePatch) -> RecurrenceRead:
        with self._write() as preferences:
            record = self._get(Recurrence, recurrence_id)
            for field, value in merged_values(RecurrenceCreate, record, patch).items():
                setattr(record, field, value)
            record.updated_at = self.clock()
            generate_occurrences(
                self.repository, record, record.updated_at, ZoneInfo(preferences.timezone)
            )
            return RecurrenceRead.model_validate(record)

    def generate_recurrence(self, recurrence_id: int) -> int:
        with self._write() as preferences:
            record = self._get(Recurrence, recurrence_id)
            return generate_occurrences(
                self.repository, record, self.clock(), ZoneInfo(preferences.timezone)
            )

    def create_capture(self, data: CaptureCreate) -> CaptureRead:
        with self.session.begin():
            return CaptureRead.model_validate(self._add_capture(data, self.clock()))

    def _add_capture(self, data: CaptureCreate, now: datetime) -> Capture:
        return self.repository.add(
            Capture(source_type=data.source_type, source_text=data.source_text, created_at=now)
        )

    def get_capture(self, capture_id: int) -> CaptureRead:
        with self.session.begin():
            return CaptureRead.model_validate(self._get(Capture, capture_id))

    def get_preferences(self) -> PreferencesRead:
        with self._write() as preferences:
            return PreferencesRead.model_validate(preferences)

    def capture_preferences(self) -> PreferencesRead:
        with self.session.begin():
            return PreferencesRead.model_validate(self.repository.preferences())

    def update_preferences(self, patch: PreferencesPatch) -> PreferencesRead:
        with self._write() as preferences:
            for field, value in merged_values(PreferencesRead, preferences, patch).items():
                setattr(preferences, field, value)
            return PreferencesRead.model_validate(preferences)

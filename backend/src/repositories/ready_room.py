from datetime import date

from sqlalchemy import delete, func, or_, select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from ..contracts import CommitmentFilters
from ..models import Capture, Commitment, Preferences, Recurrence

WORKLOAD_MODELS = (Commitment, Recurrence, Capture)


class ReadyRoomRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def ensure_preferences(self) -> Preferences:
        # As the first statement in a write transaction, this also reserves SQLite's
        # writer before schedule or seed reads can establish an older snapshot.
        self.session.execute(insert(Preferences).values(id=1).on_conflict_do_nothing())
        return self.preferences()

    def preferences(self) -> Preferences:
        return self.session.get_one(Preferences, 1)

    def has_workload(self) -> bool:
        return any(
            self.session.scalar(select(model.id).limit(1)) is not None for model in WORKLOAD_MODELS
        )

    def workload_cutoffs(self) -> tuple[int, ...]:
        return tuple(
            self.session.scalar(select(func.max(model.id))) or 0 for model in WORKLOAD_MODELS
        )

    def remove_workload_through(self, cutoffs: tuple[int, ...]) -> None:
        for model, cutoff in zip(WORKLOAD_MODELS, cutoffs, strict=True):
            self.session.execute(delete(model).where(model.id <= cutoff))

    def workload_counts(self) -> dict[str, int]:
        return {
            model.__tablename__: self.session.scalar(select(func.count()).select_from(model)) or 0
            for model in WORKLOAD_MODELS
        }

    def add[Record: (Capture, Commitment, Recurrence)](self, record: Record) -> Record:
        self.session.add(record)
        self.session.flush()
        return record

    def get[Record: (Capture, Commitment, Recurrence)](
        self,
        model: type[Record],
        record_id: int,
    ) -> Record | None:
        return self.session.get(model, record_id)

    def commitments(self, filters: CommitmentFilters) -> list[Commitment]:
        statement = select(Commitment)
        if filters.status is not None:
            statement = statement.where(Commitment.status == filters.status)
        if filters.commitment_type is not None:
            statement = statement.where(Commitment.commitment_type == filters.commitment_type)
        if filters.search:
            statement = statement.where(
                or_(
                    Commitment.title.icontains(filters.search, autoescape=True),
                    Commitment.description.icontains(filters.search, autoescape=True),
                )
            )
        if filters.from_at is not None:
            statement = statement.where(
                func.coalesce(Commitment.end_at, Commitment.due_at) >= filters.from_at
            )
        if filters.to_at is not None:
            statement = statement.where(
                func.coalesce(Commitment.start_at, Commitment.due_at) <= filters.to_at
            )
        statement = statement.order_by(
            func.coalesce(Commitment.start_at, Commitment.due_at).nulls_last(), Commitment.id
        )
        return list(self.session.scalars(statement))

    def recurrences(self, *, active_only: bool = False) -> list[Recurrence]:
        statement = select(Recurrence).order_by(Recurrence.id)
        if active_only:
            statement = statement.where(Recurrence.active.is_(True))
        return list(self.session.scalars(statement))

    def occurrence_dates(self, recurrence_id: int, first: date, last: date) -> set[date]:
        dates = self.session.scalars(
            select(Commitment.occurrence_date).where(
                Commitment.recurrence_id == recurrence_id,
                Commitment.occurrence_date.between(first, last),
            )
        )
        return {day for day in dates if day is not None}

    def add_occurrence(self, **values) -> bool:
        statement = (
            insert(Commitment)
            .values(**values)
            .on_conflict_do_nothing(
                index_elements=[Commitment.recurrence_id, Commitment.occurrence_date],
            )
            .returning(Commitment.id)
        )
        return self.session.scalar(statement) is not None

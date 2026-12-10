from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..models import DemoCounter


COUNTER_ID = 1


class CounterRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get_value(self) -> int:
        statement = select(DemoCounter.value).where(DemoCounter.id == COUNTER_ID)
        return self.session.execute(statement).scalar_one()

    def increment(self) -> int:
        statement = (
            update(DemoCounter)
            .where(DemoCounter.id == COUNTER_ID)
            .values(value=DemoCounter.value + 1)
            .returning(DemoCounter.value)
        )
        return self.session.execute(statement).scalar_one()

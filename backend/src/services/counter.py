from sqlalchemy.orm import Session

from ..repositories.counter import CounterRepository


class CounterService:
    def __init__(self, repository: CounterRepository, session: Session) -> None:
        self.repository = repository
        self.session = session

    def get_value(self) -> int:
        with self.session.begin():
            return self.repository.get_value()

    def increment(self) -> int:
        with self.session.begin():
            return self.repository.increment()

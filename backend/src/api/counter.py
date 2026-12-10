from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..repositories.counter import CounterRepository
from ..services.counter import CounterService
from .dependencies import get_db_session


router = APIRouter(prefix="/counter", tags=["counter"])


class CounterResponse(BaseModel):
    value: int


def get_counter_service(session: Annotated[Session, Depends(get_db_session)]) -> CounterService:
    return CounterService(CounterRepository(session), session)


CounterServiceDependency = Annotated[CounterService, Depends(get_counter_service)]


@router.get("")
def get_counter(service: CounterServiceDependency) -> CounterResponse:
    return CounterResponse(value=service.get_value())


@router.post("/increment")
def increment_counter(service: CounterServiceDependency) -> CounterResponse:
    return CounterResponse(value=service.increment())

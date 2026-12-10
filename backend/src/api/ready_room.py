from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Query, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from ..contracts import (
    CaptureCreate,
    CaptureRead,
    CommitmentCreate,
    CommitmentFilters,
    CommitmentPatch,
    CommitmentRead,
    GenerationRead,
    PreferencesPatch,
    PreferencesRead,
    ProgressUpdate,
    RecurrenceCreate,
    RecurrencePatch,
    RecurrenceRead,
)
from ..domain import InvalidChange, InvalidInput, NotFound
from ..services.ready_room import ReadyRoomService
from .dependencies import get_db_session


def get_service(session: Annotated[Session, Depends(get_db_session)]) -> ReadyRoomService:
    return ReadyRoomService(session)


Service = Annotated[ReadyRoomService, Depends(get_service)]
router = APIRouter()
commitments = APIRouter(prefix="/commitments", tags=["commitments"])
recurrences = APIRouter(prefix="/recurrences", tags=["recurrences"])
captures = APIRouter(prefix="/captures", tags=["captures"])
preferences = APIRouter(prefix="/preferences", tags=["preferences"])


@commitments.post("", status_code=status.HTTP_201_CREATED)
def create_commitment(data: CommitmentCreate, service: Service) -> CommitmentRead:
    return service.create_commitment(data)


@commitments.get("")
def list_commitments(
    filters: Annotated[CommitmentFilters, Query()], service: Service
) -> list[CommitmentRead]:
    return service.list_commitments(filters)


@commitments.get("/{commitment_id}")
def get_commitment(commitment_id: int, service: Service) -> CommitmentRead:
    return service.get_commitment(commitment_id)


@commitments.patch("/{commitment_id}")
def edit_commitment(commitment_id: int, data: CommitmentPatch, service: Service) -> CommitmentRead:
    return service.edit_commitment(commitment_id, data)


@commitments.patch("/{commitment_id}/progress")
def update_progress(commitment_id: int, data: ProgressUpdate, service: Service) -> CommitmentRead:
    return service.update_progress(commitment_id, data.percent_complete)


@commitments.post("/{commitment_id}/complete")
def complete_commitment(commitment_id: int, service: Service) -> CommitmentRead:
    return service.update_progress(commitment_id, 100)


@commitments.post("/{commitment_id}/cancel")
def cancel_commitment(commitment_id: int, service: Service) -> CommitmentRead:
    return service.cancel_commitment(commitment_id)


@commitments.post("/{commitment_id}/obe")
def mark_commitment_obe(commitment_id: int, service: Service) -> CommitmentRead:
    return service.mark_commitment_obe(commitment_id)


@recurrences.post("", status_code=status.HTTP_201_CREATED)
def create_recurrence(data: RecurrenceCreate, service: Service) -> RecurrenceRead:
    return service.create_recurrence(data)


@recurrences.get("")
def list_recurrences(service: Service) -> list[RecurrenceRead]:
    return service.list_recurrences()


@recurrences.get("/{recurrence_id}")
def get_recurrence(recurrence_id: int, service: Service) -> RecurrenceRead:
    return service.get_recurrence(recurrence_id)


@recurrences.patch("/{recurrence_id}")
def edit_recurrence(recurrence_id: int, data: RecurrencePatch, service: Service) -> RecurrenceRead:
    return service.edit_recurrence(recurrence_id, data)


@recurrences.post("/{recurrence_id}/generate")
def generate_recurrence(recurrence_id: int, service: Service) -> GenerationRead:
    return GenerationRead(generated=service.generate_recurrence(recurrence_id))


@captures.post("", status_code=status.HTTP_201_CREATED)
def create_capture(data: CaptureCreate, service: Service) -> CaptureRead:
    return service.create_capture(data)


@captures.get("/{capture_id}")
def get_capture(capture_id: int, service: Service) -> CaptureRead:
    return service.get_capture(capture_id)


@preferences.get("")
def get_preferences(service: Service) -> PreferencesRead:
    return service.get_preferences()


@preferences.patch("")
def update_preferences(data: PreferencesPatch, service: Service) -> PreferencesRead:
    return service.update_preferences(data)


for resource in (commitments, recurrences, captures, preferences):
    router.include_router(resource)


def register_ready_room(app: FastAPI) -> None:
    app.include_router(router)

    @app.exception_handler(NotFound)
    async def not_found(_request: Request, error: NotFound) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(error)})

    @app.exception_handler(InvalidChange)
    async def conflict(_request: Request, error: InvalidChange) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(error)})

    @app.exception_handler(InvalidInput)
    async def invalid_input(_request: Request, error: InvalidInput) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": str(error)})

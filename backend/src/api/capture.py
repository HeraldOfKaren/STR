from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from sqlalchemy.exc import SQLAlchemyError

from ..capture_contracts import (
    CaptureCapabilities,
    CaptureConfirmation,
    CaptureSource,
    ExtractionRead,
)
from ..contracts import CommitmentRead
from ..services.capture import CaptureError, CaptureExtraction, CaptureFailure, ExtractionContext
from .ready_room import Service


class CaptureRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request: Request):
            try:
                return await handler(request)
            except RequestValidationError as error:
                # Validation errors can include the original email or note in input and context.
                details = [
                    {
                        "type": item["type"],
                        "loc": item["loc"][:-1]
                        if item["type"] == "extra_forbidden"
                        else item["loc"],
                        "msg": item["msg"],
                    }
                    for item in error.errors()
                ]
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=details) from None
            except SQLAlchemyError:
                # Database exceptions can contain statement parameters, including the source.
                raise HTTPException(503, detail="The Ready Room database is unavailable.") from None

        return handle


router = APIRouter(prefix="/capture", tags=["unified capture"], route_class=CaptureRoute)
extraction_service = CaptureExtraction.from_environment()
failure_status = {
    CaptureFailure.DISABLED: 503,
    CaptureFailure.CONFIGURATION: 503,
    CaptureFailure.RATE_LIMIT: 429,
    CaptureFailure.LIFETIME_LIMIT: 429,
    CaptureFailure.TIMEOUT: 504,
    CaptureFailure.UNAVAILABLE: 503,
    CaptureFailure.REFUSAL: 422,
    CaptureFailure.INCOMPLETE: 502,
    CaptureFailure.INVALID_OUTPUT: 502,
}


def get_capture_extraction() -> CaptureExtraction:
    return extraction_service


Extraction = Annotated[CaptureExtraction, Depends(get_capture_extraction)]


@router.get("/capabilities")
def capabilities(extraction: Extraction) -> CaptureCapabilities:
    return CaptureCapabilities(available=extraction.available)


@router.post("/extract")
def extract(data: CaptureSource, extraction: Extraction, service: Service) -> ExtractionRead:
    preferences = service.capture_preferences()
    context = ExtractionContext(service.clock(), preferences.timezone, preferences.display_name)
    try:
        return extraction.extract(data, context)
    except CaptureError as error:
        raise HTTPException(failure_status[error.failure], detail=str(error)) from None


@router.post("/confirm", status_code=status.HTTP_201_CREATED)
def confirm(data: CaptureConfirmation, service: Service) -> list[CommitmentRead]:
    return service.confirm_capture(data, data.proposals)

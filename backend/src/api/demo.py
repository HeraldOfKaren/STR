from fastapi import APIRouter, HTTPException, Request
from sqlalchemy.exc import SQLAlchemyError

from ..access_control import access_control, flag
from ..contracts import DemoResetRead, DemoResetRequest
from .ready_room import Service

router = APIRouter(prefix="/demo", tags=["demo"])


@router.get("/capabilities")
def capabilities() -> dict[str, bool]:
    return {"reset_enabled": flag("DEMO_RESET_ENABLED", False)}


@router.post("/reset")
def reset(_confirmation: DemoResetRequest, request: Request, service: Service) -> DemoResetRead:
    if not flag("DEMO_RESET_ENABLED", False):
        raise HTTPException(403, "Demonstration reset is disabled.")
    # Apply the same origin policy to this destructive action in unauthenticated local mode.
    if not access_control(request).accepts_origin(request):
        raise HTTPException(403, "Cross-origin requests are not allowed.")
    try:
        return service.reset_demo_workload()
    except SQLAlchemyError:
        raise HTTPException(503, "Could not reset the demonstration workload.") from None

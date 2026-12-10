from collections.abc import Callable
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Response

from ..attention import ScanResult
from ..domain import utc_now
from ..services.scan import ScanService
from .ready_room import Service

router = APIRouter(tags=["scan"])


def get_scan_clock() -> Callable[[], datetime]:
    return utc_now


@router.get("/scan", summary="Assess current commitments against available capacity")
def scan(
    service: Service,
    clock: Annotated[Callable[[], datetime], Depends(get_scan_clock)],
    response: Response,
) -> ScanResult:
    response.headers["Cache-Control"] = "no-store"
    return ScanService(service, clock).scan()

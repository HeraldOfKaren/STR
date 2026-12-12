from typing import Annotated

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.requests import ClientDisconnect

from ..access_control import COOKIE, access_control

router = APIRouter(prefix="/auth", tags=["auth"])
MAX_LOGIN_BODY = 4096


class AuthStatus(BaseModel):
    enabled: bool
    authenticated: bool


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    access_code: Annotated[str, Field(min_length=1, max_length=256)]


@router.get("/status")
def status(request: Request) -> AuthStatus:
    control = access_control(request)
    return AuthStatus(enabled=control.enabled, authenticated=control.authenticated(request))


@router.post("/login")
async def login(request: Request, response: Response) -> AuthStatus:
    control = access_control(request)
    if not control.enabled:
        return AuthStatus(enabled=False, authenticated=False)
    if (
        request.headers.get("content-type", "").partition(";")[0].strip().lower()
        != "application/json"
    ):
        raise HTTPException(415, "Send the access code as JSON.")

    submitted = b""
    body = bytearray()
    try:
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_LOGIN_BODY:
                break
            body.extend(chunk)
        else:
            submitted = LoginRequest.model_validate_json(body).access_code.encode()
    except ValidationError, UnicodeError, ClientDisconnect:
        pass

    source = request.client.host if request.client else "unknown"
    valid, retry = control.limiter.check(source, submitted, control.code)
    if retry is not None:
        raise HTTPException(
            429,
            "Too many sign-in attempts. Wait a few minutes and try again.",
            headers={"Retry-After": str(retry)},
        )
    if not valid:
        raise HTTPException(401, "Invalid access code.")
    response.set_cookie(
        COOKIE,
        control.serializer.dumps(1),
        max_age=control.ttl,
        httponly=True,
        secure=control.secure,
        samesite="strict",
        path="/",
    )
    return AuthStatus(enabled=True, authenticated=True)


@router.post("/logout")
def logout(request: Request, response: Response) -> AuthStatus:
    control = access_control(request)
    if control.enabled:
        response.delete_cookie(
            COOKIE, secure=control.secure, httponly=True, samesite="strict", path="/"
        )
    return AuthStatus(enabled=control.enabled, authenticated=False)

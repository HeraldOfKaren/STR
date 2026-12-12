from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ..access_control import access_control

PUBLIC_ENDPOINTS = {
    ("GET", "/health"),
    ("GET", "/version"),
    ("GET", "/auth/status"),
    ("POST", "/auth/login"),
    ("POST", "/auth/logout"),
}
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


class AccessMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def no_store(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["Cache-Control"] = "no-store"
            await send(message)

        request = Request(scope, receive)
        control = access_control(request)
        mount = scope.get("root_path", "").rstrip("/")
        path = scope["path"]
        if mount and (path == mount or path.startswith(f"{mount}/")):
            path = path[len(mount) :]
        if control.enabled:
            detail = None
            if (request.method, path) not in PUBLIC_ENDPOINTS and not control.authenticated(
                request
            ):
                detail = (401, "Sign in to Ready Room to continue.")
            elif request.method not in SAFE_METHODS:
                if not control.accepts_origin(request):
                    detail = (403, "Cross-origin requests are not allowed.")
                elif (content_type := request.headers.get("content-type", "")).strip():
                    media_type = content_type.partition(";")[0].strip().lower()
                    if media_type != "application/json" and not (
                        media_type.startswith("application/") and media_type.endswith("+json")
                    ):
                        detail = (415, "Send request bodies as JSON.")
            if detail is not None:
                status, message = detail
                await JSONResponse({"detail": message}, status_code=status)(
                    scope, receive, no_store
                )
                return
        await self.app(scope, receive, no_store)

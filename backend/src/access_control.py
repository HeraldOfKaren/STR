from collections import deque
from hashlib import sha256
from math import ceil
from os import getenv
from secrets import compare_digest
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit

from itsdangerous import BadData, URLSafeTimedSerializer
from starlette.requests import Request

COOKIE = "ready_room_session"
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
LOGIN_WINDOW = 300
SOURCE_LIMIT = 5
GLOBAL_LIMIT = 60


def flag(name: str, default: bool) -> bool:
    value = getenv(name, "true" if default else "false").strip().lower()
    if value not in {"true", "false", "1", "0"}:
        raise RuntimeError(f"{name} must be true or false.")
    return value in {"true", "1"}


def origin_parts(value: str) -> tuple[str, str, int] | None:
    try:
        url = urlsplit(value)
        if (
            url.scheme in {"http", "https"}
            and url.hostname
            and url.username is None
            and not (url.path or url.query or url.fragment)
            and not any(char.isspace() or char in "\\?#" for char in value)
        ):
            port = url.port
            if port != 0:
                return (
                    url.scheme,
                    url.hostname,
                    port if port is not None else (443 if url.scheme == "https" else 80),
                )
    except ValueError:
        pass
    return None


class LoginLimiter:
    def __init__(self) -> None:
        self.lock = Lock()
        self.attempts: deque[float] = deque()
        self.failures: dict[str, deque[float]] = {}

    def check(self, source: str, submitted: bytes, expected: bytes) -> tuple[bool, int | None]:
        with self.lock:
            now = monotonic()
            cutoff = now - LOGIN_WINDOW
            while self.attempts and self.attempts[0] <= cutoff:
                self.attempts.popleft()
            if len(self.attempts) >= GLOBAL_LIMIT:
                return False, ceil(self.attempts[0] - cutoff)
            for key, times in list(self.failures.items()):
                while times and times[0] <= cutoff:
                    times.popleft()
                if not times:
                    del self.failures[key]
            failures = self.failures.get(source)
            if failures is not None and len(failures) >= SOURCE_LIMIT:
                return False, ceil(failures[0] - cutoff)
            self.attempts.append(now)
            if compare_digest(submitted, expected):
                self.failures.pop(source, None)
                return True, None
            # The global limit bounds the number of source entries in this window.
            self.failures.setdefault(source, deque()).append(now)
            return False, None


class AccessControl:
    def __init__(self) -> None:
        self.enabled = flag("ACCESS_CONTROL_ENABLED", False)
        origin = getenv("DEMO_APP_ORIGIN", "")
        self.origin = origin_parts(origin)
        if not self.enabled:
            self.secure = False
            return

        code = getenv("DEMO_ACCESS_CODE", "")
        key = getenv("SESSION_SIGNING_KEY", "")
        if not 16 <= len(code) <= 256 or len(set(code)) < 8 or code != code.strip():
            raise RuntimeError("DEMO_ACCESS_CODE must be a strong code of 16–256 characters.")
        if (
            len(key) < 43
            or len(set(key)) < 16
            or any(char.isspace() for char in key)
            or key == code
        ):
            raise RuntimeError("SESSION_SIGNING_KEY must be a separate high-entropy secret.")
        try:
            self.ttl = int(getenv("SESSION_TTL_SECONDS", "86400"))
        except ValueError:
            self.ttl = 0
        if not 1 <= self.ttl <= 31_536_000:
            raise RuntimeError("SESSION_TTL_SECONDS must be between 1 second and 1 year.")
        self.secure = flag("SESSION_COOKIE_SECURE", True)
        if getenv("RENDER") == "true":
            if not self.secure:
                raise RuntimeError("SESSION_COOKIE_SECURE must be true on Render.")
            if not origin:
                raise RuntimeError("DEMO_APP_ORIGIN is required on Render.")
        if origin and (
            not self.origin
            or (self.origin[0] != "https" and (self.secure or self.origin[1] not in LOOPBACK_HOSTS))
            or (not self.secure and self.origin[1] not in LOOPBACK_HOSTS)
        ):
            raise RuntimeError(
                "DEMO_APP_ORIGIN must be an HTTPS origin or an explicit local origin."
            )

        self.code = code.encode()
        # The salt is used internally by ItsDangerous and never enters the serialized payload.
        self.serializer = URLSafeTimedSerializer(
            key,
            salt=f"ready-room-session-v1:{code}",
            signer_kwargs={"digest_method": sha256, "key_derivation": "hmac"},
        )
        self.limiter = LoginLimiter()

    def authenticated(self, request: Request) -> bool:
        if not self.enabled:
            return False
        cookie = request.cookies.get(COOKIE)
        if not cookie or len(cookie) > 512:
            return False
        try:
            return self.serializer.loads(cookie, max_age=self.ttl) == 1
        except BadData:
            return False

    def accepts_origin(self, request: Request) -> bool:
        if request.headers.get("sec-fetch-site") not in {None, "none", "same-origin"}:
            return False
        supplied = request.headers.getlist("origin")
        if not supplied:
            return True
        if len(supplied) != 1 or (origin := origin_parts(supplied[0])) is None:
            return False
        if self.origin:
            return origin == self.origin
        scheme, host, _ = origin
        return (
            host in LOOPBACK_HOSTS
            and (scheme == "https" or not self.secure)
            and origin == origin_parts(f"{scheme}://{request.headers.get('host', '')}")
        )


def access_control(request: Request) -> AccessControl:
    control = getattr(request.app.state, "access_control", None)
    if control is None:
        # Some ASGI consumers use the disabled application without running its lifespan.
        if flag("ACCESS_CONTROL_ENABLED", False):
            raise RuntimeError("Access control requires the application lifespan.")
        control = AccessControl()
    return control

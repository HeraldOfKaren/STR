from contextlib import asynccontextmanager
from pathlib import Path
from secrets import token_urlsafe

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from itsdangerous import TimestampSigner

from backend.src import access_control
from backend.src.access_control import COOKIE, LoginLimiter
from backend.src.api.capture import get_capture_extraction
from backend.src.main import app as api


@asynccontextmanager
async def lifespan(_app):
    async with api.router.lifespan_context(api):
        yield


@pytest.fixture
def deployment(monkeypatch, tmp_path):
    monkeypatch.delenv("RENDER", raising=False)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'demo.db').as_posix()}")
    monkeypatch.setenv("ACCESS_CONTROL_ENABLED", "true")
    code = token_urlsafe(24)
    monkeypatch.setenv("DEMO_ACCESS_CODE", code)
    monkeypatch.setenv("SESSION_SIGNING_KEY", token_urlsafe(48))
    monkeypatch.setenv("DEMO_APP_ORIGIN", "https://ready-room.example")
    monkeypatch.delenv("SESSION_TTL_SECONDS", raising=False)
    monkeypatch.delenv("SESSION_COOKIE_SECURE", raising=False)
    command.upgrade(Config(str(Path(__file__).parents[1] / "alembic.ini")), "head")
    app = FastAPI(lifespan=lifespan)
    app.mount("/api", api)
    return app, code


def client_for(app, base_url="https://ready-room.example"):
    return TestClient(app, base_url=base_url)


def login(client, code):
    return client.post("/api/auth/login", json={"access_code": code})


def test_disabled_workflow(deployment, monkeypatch):
    app, _ = deployment
    monkeypatch.delenv("ACCESS_CONTROL_ENABLED")
    monkeypatch.delenv("DEMO_ACCESS_CODE")
    monkeypatch.delenv("SESSION_SIGNING_KEY")
    with client_for(app) as client:
        assert client.get("/api/auth/status").json() == {"enabled": False, "authenticated": False}
        assert client.get("/api/scan").status_code == 200
        assert client.post("/api/counter/increment").json() == {"value": 1}
        assert "set-cookie" not in login(client, "invalid").headers


@pytest.mark.parametrize(
    ("var", "value"),
    [
        ("ACCESS_CONTROL_ENABLED", "maybe"),
        ("DEMO_ACCESS_CODE", ""),
        ("DEMO_ACCESS_CODE", "x" * 24),
        ("SESSION_SIGNING_KEY", ""),
        ("SESSION_SIGNING_KEY", "z" * 65),
        ("SESSION_TTL_SECONDS", "0"),
        ("SESSION_COOKIE_SECURE", "false"),
        ("DEMO_APP_ORIGIN", "https://ready-room.example/path"),
    ],
)
def test_invalid_configuration_refuses_startup(deployment, monkeypatch, var, value):
    app, _ = deployment
    monkeypatch.setenv(var, value)
    with pytest.raises(
        RuntimeError, match=var if var != "SESSION_COOKIE_SECURE" else "DEMO_APP_ORIGIN"
    ):
        with client_for(app):
            pytest.fail("Startup accepted invalid access settings")


def test_login_cookie_status_logout_and_public_endpoints(deployment):
    app, code = deployment
    with client_for(app) as client:
        status = client.get("/api/auth/status")
        assert status.json() == {"enabled": True, "authenticated": False}
        assert status.headers["cache-control"] == "no-store"
        assert client.get("/api/health").json() == {"status": "healthy"}
        assert client.get("/api/version").json()["version"]
        assert client.get("/api/docs").status_code == 401
        assert client.get("/api/openapi.json").status_code == 401
        wrong = login(client, "wrong")
        assert wrong.status_code == 401
        assert wrong.json() == {"detail": "Invalid access code."}
        assert "set-cookie" not in wrong.headers
        result = login(client, code)
        assert result.json() == {"enabled": True, "authenticated": True}
        assert result.headers["cache-control"] == "no-store"
        cookie = result.headers["set-cookie"].lower()
        assert all(
            attr in cookie
            for attr in ("httponly", "secure", "samesite=strict", "path=/", "max-age=86400")
        )
        assert "domain=" not in cookie and code.lower() not in cookie
        assert client.get("/api/counter").headers["cache-control"] == "no-store"
        assert client.get("/api/scan").status_code == 200
        assert client.get("/api/auth/status").json()["authenticated"] is True
        assert client.get("/api/openapi.json").status_code == 200
        logout = client.post("/api/auth/logout")
        assert logout.json() == {"enabled": True, "authenticated": False}
        assert "max-age=0" in logout.headers["set-cookie"].lower()
        assert client.cookies.get(COOKIE) is None
        assert client.get("/api/counter").status_code == 401


def test_default_protection_precedes_provider_or_database_actions(deployment, monkeypatch):
    app, code = deployment

    def unexpected():
        pytest.fail("An unauthenticated request invoked the extraction dependency")

    monkeypatch.setitem(api.dependency_overrides, get_capture_extraction, unexpected)
    with client_for(app) as client:
        for method, resource in (
            ("GET", "commitments"),
            ("GET", "recurrences"),
            ("GET", "captures/1"),
            ("GET", "preferences"),
            ("GET", "scan"),
            ("GET", "capture/capabilities"),
            ("GET", "counter"),
            ("GET", "items/100"),
            ("GET", "future-api"),
            ("POST", "counter/increment"),
            ("POST", "capture/extract"),
            ("POST", "capture/confirm"),
        ):
            assert client.request(method, f"/api/{resource}").status_code == 401
        assert login(client, code).status_code == 200
        assert client.get("/api/counter").json() == {"value": 0}
        assert client.get("/api/items/100").status_code == 200
        assert client.get("/api/future-api").status_code == 404


def test_origin_and_json_validation(deployment):
    app, code = deployment
    with client_for(app) as client:
        assert (
            client.post(
                "/api/auth/login",
                json={"access_code": code},
                headers={"Origin": "https://other.example"},
            ).status_code
            == 403
        )
        assert client.post("/api/auth/login", data={"access_code": code}).status_code == 415
        assert login(client, code).status_code == 200
        for headers in (
            {"Origin": "https://other.example", "X-Forwarded-Host": "other.example"},
            {"Sec-Fetch-Site": "cross-site"},
            {"Origin": "null"},
        ):
            assert client.post("/api/counter/increment", headers=headers).status_code == 403
        assert (
            client.post("/api/auth/logout", headers={"Origin": "https://other.example"}).status_code
            == 403
        )
        assert client.post("/api/commitments", data={"title": "Form"}).status_code == 415
        assert client.get("/api/counter").json() == {"value": 0}
        assert client.post(
            "/api/counter/increment",
            headers={"Origin": "https://ready-room.example", "Sec-Fetch-Site": "same-origin"},
        ).json() == {"value": 1}


def test_insecure_cookie_works_for_local_http_only(deployment, monkeypatch):
    app, code = deployment
    monkeypatch.delenv("DEMO_APP_ORIGIN")
    monkeypatch.setenv("SESSION_COOKIE_SECURE", "false")
    with client_for(app, "http://localhost:4200") as client:
        result = client.post(
            "/api/auth/login",
            json={"access_code": code},
            headers={"Origin": "http://localhost:4200"},
        )
        assert result.status_code == 200
        assert "secure" not in result.headers["set-cookie"].lower()
        assert client.get("/api/auth/status").json()["authenticated"] is True
        assert (
            client.post(
                "/api/counter/increment", headers={"Origin": "http://localhost:8000"}
            ).status_code
            == 403
        )


@pytest.mark.parametrize(
    ("var", "value"), [("DEMO_APP_ORIGIN", ""), ("SESSION_COOKIE_SECURE", "false")]
)
def test_render_requires_explicit_origin_and_secure_cookie(deployment, monkeypatch, var, value):
    app, _ = deployment
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.setenv(var, value)
    with pytest.raises(RuntimeError, match=var):
        with client_for(app):
            pytest.fail("Render startup accepted invalid access settings")


def test_invalid_expired_and_rotated_sessions(deployment, monkeypatch):
    app, code = deployment
    now = 1000
    monkeypatch.setattr(TimestampSigner, "get_timestamp", lambda _self: now)
    monkeypatch.setenv("SESSION_TTL_SECONDS", "2")
    with client_for(app) as client:
        assert login(client, code).status_code == 200
        signed = client.cookies.get(COOKIE)
        client.cookies.set(
            COOKIE, ("x" if signed[0] != "x" else "y") + signed[1:], domain="ready-room.example"
        )
        assert client.get("/api/scan").status_code == 401
        client.cookies.set(COOKIE, signed, domain="ready-room.example")
        now += 3
        assert client.get("/api/scan").status_code == 401
        now -= 3
        assert client.get("/api/scan").status_code == 200
    for secret in ("DEMO_ACCESS_CODE", "SESSION_SIGNING_KEY"):
        with monkeypatch.context() as context:
            context.setenv(secret, token_urlsafe(48))
            with client_for(app) as client:
                client.cookies.set(COOKIE, signed, domain="ready-room.example")
                assert client.get("/api/scan").status_code == 401


def test_per_source_limit_ignores_forwarding_headers(deployment, monkeypatch):
    app, code = deployment
    now = 1000
    monkeypatch.setattr(access_control, "monotonic", lambda: now)
    with client_for(app) as client:
        for index in range(5):
            assert (
                client.post(
                    "/api/auth/login",
                    json={"access_code": "wrong"},
                    headers={"X-Forwarded-For": f"192.0.2.{index}"},
                ).status_code
                == 401
            )
        limited = login(client, code)
        assert limited.status_code == 429 and limited.headers["retry-after"] == "300"
        assert limited.headers["cache-control"] == "no-store"
        now += 301
        assert login(client, code).status_code == 200


def test_global_limit_bounds_and_expires_source_state(monkeypatch):
    limiter = LoginLimiter()
    now = 1000
    monkeypatch.setattr(access_control, "monotonic", lambda: now)
    for index in range(60):
        assert limiter.check(str(index), b"wrong", b"expected") == (False, None)
    assert limiter.check("another source", b"expected", b"expected") == (False, 300)
    assert len(limiter.failures) == 60
    now += 301
    assert limiter.check("another source", b"expected", b"expected") == (True, None)
    assert not limiter.failures

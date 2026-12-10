import asyncio
import json

import pytest

from backend.src.main import app


@pytest.mark.parametrize("sha", [None, "1234567890abcdef1234567890abcdef12345678"])
def test_version_returns_uncached_build_metadata(sha, monkeypatch):
    if sha is None:
        monkeypatch.delenv("BUILD_SHA", raising=False)
    else:
        monkeypatch.setenv("BUILD_SHA", sha)

    messages = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        messages.append(message)

    asyncio.run(
        app(
            {
                "type": "http",
                "asgi": {"version": "3.0", "spec_version": "2.4"},
                "http_version": "1.1",
                "method": "GET",
                "scheme": "http",
                "path": "/version",
                "root_path": "",
                "query_string": b"",
                "headers": [],
            },
            receive,
            send,
        )
    )

    response, body = messages
    headers = dict(response["headers"])
    assert response["status"] == 200
    assert headers[b"content-type"] == b"application/json"
    assert headers[b"cache-control"] == b"no-store"
    assert json.loads(body["body"]) == {"version": sha or "local"}


def test_version_openapi_schema():
    schema = app.openapi()
    response = schema["paths"]["/version"]["get"]["responses"]["200"]
    assert response["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/VersionResponse",
    }
    assert schema["components"]["schemas"]["VersionResponse"]["required"] == ["version"]

import json
import unittest

from backend.src.main import app


class HealthTest(unittest.IsolatedAsyncioTestCase):
    async def test_health_returns_json(self):
        messages = []

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            messages.append(message)

        await app(
            {
                "type": "http",
                "asgi": {"version": "3.0", "spec_version": "2.4"},
                "http_version": "1.1",
                "method": "GET",
                "scheme": "http",
                "path": "/health",
                "root_path": "",
                "query_string": b"",
                "headers": [],
            },
            receive,
            send,
        )

        response, body = messages
        self.assertEqual(response["status"], 200)
        self.assertEqual(dict(response["headers"])[b"content-type"], b"application/json")
        self.assertEqual(json.loads(body["body"]), {"status": "healthy"})

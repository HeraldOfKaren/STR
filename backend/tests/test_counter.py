import asyncio
import json
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from sqlalchemy import event, inspect, update
from sqlalchemy.engine import URL
from sqlalchemy.exc import IntegrityError

from backend.src.database.engine import create_database_engine
from backend.src.database.session import create_session_factory, session_scope
from backend.src.main import app as api
from backend.src.models import DemoCounter
from backend.src.repositories.counter import CounterRepository
from backend.src.services.counter import CounterService


class CounterTest(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.url = URL.create("sqlite", database=(directory / "counter.db").as_posix())
        self.config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        self.database_env = {"DATABASE_URL": self.url.render_as_string(hide_password=False)}
        self.upgrade()
        self.engine = create_database_engine(self.url)
        self.addCleanup(self.engine.dispose)
        self.sessions = create_session_factory(self.engine)

    def upgrade(self):
        with patch.dict(os.environ, self.database_env):
            command.upgrade(self.config, "head")

    def get_value(self):
        with session_scope(self.sessions) as session:
            return CounterRepository(session).get_value()

    def increment(self):
        with session_scope(self.sessions) as session:
            return CounterService(CounterRepository(session), session).increment()

    def test_migration_creates_and_seeds_counter(self):
        with session_scope(self.sessions) as session:
            row = session.get(DemoCounter, 1)
            self.assertEqual((row.id, row.value), (1, 0))

    def test_migration_downgrade_removes_counter_table(self):
        with patch.dict(os.environ, self.database_env):
            command.downgrade(self.config, "0001_baseline")
        self.assertFalse(inspect(self.engine).has_table("demo_counter"))

    def test_database_rejects_negative_counter(self):
        with self.assertRaises(IntegrityError):
            with self.engine.begin() as connection:
                connection.execute(update(DemoCounter).values(value=-1))
        self.assertEqual(self.get_value(), 0)

    def test_repository_returns_current_value(self):
        self.assertEqual(self.get_value(), 0)

    def test_repository_increment_is_a_single_update_without_commit(self):
        statements = []

        @event.listens_for(self.engine, "before_cursor_execute")
        def record_statement(_connection, _cursor, statement, *_extra):
            statements.append(statement)

        with session_scope(self.sessions) as session:
            self.assertEqual(CounterRepository(session).increment(), 1)
        self.assertEqual(len(statements), 1)
        self.assertTrue(statements[0].startswith("UPDATE demo_counter"))
        self.assertIn("RETURNING", statements[0])
        self.assertEqual(self.get_value(), 0)

    def test_service_commits_each_sequential_increment(self):
        self.assertEqual([self.increment() for _ in range(3)], [1, 2, 3])
        self.assertEqual(self.get_value(), 3)

    def test_concurrent_increments_do_not_lose_updates(self):
        workers = 8
        start = Barrier(workers)

        def increment_several_times():
            start.wait(timeout=10)
            return [self.increment() for _ in range(4)]

        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = [executor.submit(increment_several_times) for _ in range(workers)]
            values = [value for future in futures for value in future.result()]
        self.assertEqual(sorted(values), list(range(1, 33)))
        self.assertEqual(self.get_value(), 32)

    def test_service_rolls_back_when_increment_fails(self):
        class FailingRepository(CounterRepository):
            def increment(self):
                super().increment()
                raise RuntimeError("increment failed after update")

        with session_scope(self.sessions) as session:
            service = CounterService(FailingRepository(session), session)
            with self.assertRaisesRegex(RuntimeError, "increment failed"):
                service.increment()
            self.assertFalse(session.in_transaction())
        self.assertEqual(self.get_value(), 0)

    def test_counter_survives_engine_recreation_and_repeated_upgrade(self):
        self.assertEqual(self.increment(), 1)
        self.assertEqual(self.increment(), 2)
        self.engine.dispose()
        self.upgrade()
        self.upgrade()
        reopened = create_database_engine(self.url)
        self.addCleanup(reopened.dispose)
        with session_scope(create_session_factory(reopened)) as session:
            self.assertEqual(CounterRepository(session).get_value(), 2)

    def test_api_responses_and_openapi_schemas(self):
        web = FastAPI()
        web.mount("/api", api)

        async def request(method, path):
            messages = []

            async def receive():
                return {"type": "http.request", "body": b"", "more_body": False}

            async def send(message):
                messages.append(message)

            await web(
                {
                    "type": "http",
                    "asgi": {"version": "3.0", "spec_version": "2.4"},
                    "http_version": "1.1",
                    "method": method,
                    "scheme": "http",
                    "path": path,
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
            return json.loads(body["body"])

        async def check_api():
            async with api.router.lifespan_context(api):
                self.assertEqual(await request("GET", "/api/counter"), {"value": 0})
                self.assertEqual(await request("POST", "/api/counter/increment"), {"value": 1})
                self.assertEqual(await request("GET", "/api/counter"), {"value": 1})
                schema = await request("GET", "/api/openapi.json")

            for path, method in (("/counter", "get"), ("/counter/increment", "post")):
                response = schema["paths"][path][method]["responses"]["200"]
                reference = response["content"]["application/json"]["schema"]["$ref"]
                model = schema["components"]["schemas"][reference.rsplit("/", 1)[-1]]
                self.assertEqual(model["required"], ["value"])
                self.assertEqual(set(model["properties"]), {"value"})
                self.assertEqual(model["properties"]["value"]["type"], "integer")

        with patch.dict(os.environ, self.database_env):
            asyncio.run(check_api())

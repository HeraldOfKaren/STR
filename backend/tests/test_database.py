import os
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text
from sqlalchemy.engine import URL
from sqlalchemy.exc import IntegrityError

from backend.src.database.config import get_database_url
from backend.src.database.engine import create_database_engine
from backend.src.database.session import create_session_factory, session_scope

ROOT = Path(__file__).resolve().parents[2]


class DatabaseTest(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.directory = Path(directory)
        self.url = self.database_url("test.db")
        self.engine = self.make_engine(self.url)
        self.sessions = create_session_factory(self.engine)

    def database_url(self, filename):
        return URL.create("sqlite", database=(self.directory / filename).as_posix())

    def make_engine(self, url):
        engine = create_database_engine(url)
        self.addCleanup(engine.dispose)
        return engine

    def create_test_table(self):
        with self.engine.begin() as connection:
            connection.exec_driver_sql("CREATE TABLE example (value INTEGER NOT NULL)")

    def test_injected_url_and_connectivity(self):
        self.assertEqual(self.engine.url, self.url)
        with self.engine.connect() as connection:
            self.assertEqual(connection.exec_driver_sql("SELECT 1").scalar_one(), 1)
        self.assertTrue((self.directory / "test.db").is_file())

    def test_default_url_points_to_repository_data_directory(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(Path(get_database_url().database), ROOT / "data" / "str.db")

    def test_session_releases_connection(self):
        with session_scope(self.sessions) as session:
            self.assertEqual(session.execute(text("SELECT 1")).scalar_one(), 1)
            self.assertEqual(self.engine.pool.checkedout(), 1)
        self.assertFalse(session.in_transaction())
        self.assertEqual(self.engine.pool.checkedout(), 0)

    def test_caller_commit_persists_changes(self):
        self.create_test_table()
        with session_scope(self.sessions) as session:
            session.execute(text("INSERT INTO example VALUES (1)"))
            session.commit()
        with self.engine.connect() as connection:
            self.assertEqual(
                connection.exec_driver_sql("SELECT value FROM example").scalar_one(), 1
            )

    def test_normal_exit_does_not_commit(self):
        self.create_test_table()
        with session_scope(self.sessions) as session:
            session.execute(text("INSERT INTO example VALUES (1)"))
        with self.engine.connect() as connection:
            self.assertEqual(
                connection.exec_driver_sql("SELECT COUNT(*) FROM example").scalar_one(), 0
            )

    def test_exception_rolls_back_and_releases_connection(self):
        self.create_test_table()
        with self.assertRaisesRegex(RuntimeError, "cancel the work"):
            with session_scope(self.sessions) as session:
                session.execute(text("INSERT INTO example VALUES (1)"))
                raise RuntimeError("cancel the work")
        self.assertEqual(self.engine.pool.checkedout(), 0)
        with self.engine.connect() as connection:
            self.assertEqual(
                connection.exec_driver_sql("SELECT COUNT(*) FROM example").scalar_one(), 0
            )

    def test_foreign_keys_are_enforced(self):
        with self.engine.begin() as connection:
            connection.exec_driver_sql("CREATE TABLE parent (id INTEGER PRIMARY KEY)")
            connection.exec_driver_sql(
                "CREATE TABLE child (parent_id INTEGER REFERENCES parent (id))"
            )
        with self.assertRaises(IntegrityError):
            with self.engine.begin() as connection:
                connection.exec_driver_sql("INSERT INTO child VALUES (42)")

    def test_busy_timeout(self):
        with self.engine.connect() as connection:
            self.assertEqual(connection.exec_driver_sql("PRAGMA busy_timeout").scalar_one(), 5000)

    def test_file_backed_database_uses_wal(self):
        with self.engine.connect() as connection:
            self.assertEqual(connection.exec_driver_sql("PRAGMA journal_mode").scalar_one(), "wal")

    def test_sqlite_connection_can_be_reused_on_another_thread(self):
        with self.engine.connect() as connection:
            connection.exec_driver_sql("CREATE TEMP TABLE thread_test (value INTEGER)")
            connection.commit()

        def use_pooled_connection():
            with self.engine.connect() as connection:
                return connection.exec_driver_sql("SELECT COUNT(*) FROM thread_test").scalar_one()

        with ThreadPoolExecutor(max_workers=1) as executor:
            self.assertEqual(executor.submit(use_pooled_connection).result(timeout=5), 0)

    def test_in_memory_database_uses_memory_journal(self):
        with self.make_engine("sqlite:///:memory:").connect() as connection:
            self.assertEqual(
                connection.exec_driver_sql("PRAGMA journal_mode").scalar_one(), "memory"
            )

    def test_databases_are_isolated(self):
        self.create_test_table()
        other_engine = self.make_engine(self.database_url("other.db"))
        self.assertTrue(inspect(self.engine).has_table("example"))
        self.assertFalse(inspect(other_engine).has_table("example"))

    def test_alembic_upgrade_head_is_repeatable(self):
        config_path = ROOT / "backend" / "alembic.ini"
        env = {**os.environ, "DATABASE_URL": self.url.render_as_string(hide_password=False)}
        command = [
            sys.executable,
            "-B",
            "-m",
            "alembic",
            "-c",
            str(config_path),
            "upgrade",
            "head",
        ]
        for _ in range(2):
            result = subprocess.run(
                command, cwd=self.directory, env=env, capture_output=True, text=True
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        with self.engine.connect() as connection:
            versions = connection.exec_driver_sql("SELECT version_num FROM alembic_version")
            head = ScriptDirectory.from_config(Config(str(config_path))).get_current_head()
            self.assertEqual(versions.scalars().all(), [head])

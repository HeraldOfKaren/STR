import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated
from urllib.parse import urlencode

import pytest
from alembic import command
from alembic.config import Config
from fastapi import Depends, FastAPI
from sqlalchemy import select, update
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session

from backend.src.api.dependencies import get_db_session
from backend.src.api.ready_room import get_service
from backend.src.api.scan import get_scan_clock
from backend.src.contracts import CommitmentCreate, CommitmentPatch
from backend.src.database.engine import create_database_engine
from backend.src.database.session import create_session_factory, session_scope
from backend.src.main import app
from backend.src.models import Commitment
from backend.src.services.ready_room import ReadyRoomService
from backend.src.services.scan import ScanService

AS_OF = datetime(2026, 12, 7, 15, tzinfo=UTC)  # Monday at 08:00 in Denver.


@pytest.fixture
def database(tmp_path, monkeypatch):
    url = URL.create("sqlite", database=(tmp_path / "scan.db").as_posix())
    monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    engine = create_database_engine(url)
    try:
        yield engine, config
    finally:
        engine.dispose()


def test_scan_endpoint_reassesses_seeded_report_after_api_changes(database, monkeypatch):
    engine, config = database
    command.upgrade(config, "head")
    sessions = create_session_factory(engine)
    with session_scope(sessions) as session:
        ReadyRoomService(session, lambda: AS_OF).initialize()

    monkeypatch.setattr(app.state, "session_factory", sessions, raising=False)
    monkeypatch.setitem(app.dependency_overrides, get_scan_clock, lambda: lambda: AS_OF)

    def fixed_clock_service(session: Annotated[Session, Depends(get_db_session)]):
        return ReadyRoomService(session, lambda: AS_OF)

    monkeypatch.setitem(app.dependency_overrides, get_service, fixed_clock_service)
    web = FastAPI()
    web.mount("/api", app)

    async def request(method, path, expected=200, data=None, query=None):
        messages = []

        async def receive():
            return {
                "type": "http.request",
                "body": json.dumps(data).encode() if data is not None else b"",
            }

        async def send(message):
            messages.append(message)

        await web(
            {
                "type": "http",
                "asgi": {"version": "3.0", "spec_version": "2.4"},
                "http_version": "1.1",
                "method": method,
                "scheme": "http",
                "path": "/api" + path,
                "root_path": "",
                "query_string": urlencode(query or {}).encode(),
                "headers": [(b"content-type", b"application/json")],
            },
            receive,
            send,
        )
        response, body = messages
        result = json.loads(body["body"])
        assert response["status"] == expected, result
        if path == "/scan":
            assert dict(response["headers"])[b"cache-control"] == b"no-store"
        return result

    async def check():
        initial = await request("GET", "/scan")
        assert initial == await request("GET", "/scan")
        assert initial["as_of"] == "2026-12-07T15:00:00Z"
        assert initial["horizon_start"] == "2026-12-07" and len(initial["daily_capacity"]) == 30
        assert initial["timezone"] == "America/Denver"
        report = next(
            item
            for item in initial["assessments"]
            if "Friday administrative report" in item["title"]
        )
        assert report["remaining_effort_minutes"] == 240
        assert report["attention_date"] == "2026-12-10"
        report_path = f"/commitments/{report['commitment_id']}"

        async def report_assessment():
            return next(
                item
                for item in (await request("GET", "/scan"))["assessments"]
                if item["commitment_id"] == report["commitment_id"]
            )

        appointment = await request(
            "POST",
            "/commitments",
            201,
            {
                "title": "Unexpected paperwork appointment",
                "commitment_type": "FIXED",
                "start_at": "2026-12-10T10:00-07:00",
                "end_at": "2026-12-10T17:00-07:00",
            },
        )
        shifted = await report_assessment()
        assert shifted["attention_date"] == "2026-12-09"
        assert shifted["unallocated_minutes"] == 0

        source = await request(
            "POST",
            "/captures",
            201,
            {"source_type": "NOTE", "source_text": "Temporary administrative backlog"},
        )
        competing = await request(
            "POST",
            "/commitments",
            201,
            {
                "title": "Additional administrative backlog",
                "commitment_type": "FLEXIBLE",
                "due_at": "2026-12-10T17:00-07:00",
                "estimated_effort_minutes": 4800,
                "capture_id": source["id"],
            },
        )
        stressed = await report_assessment()
        assert stressed["classification"] == "AT_RISK"
        assert stressed["unallocated_minutes"] == 192
        assert "192-minute shortfall" in stressed["explanation"]

        await request("PATCH", report_path + "/progress", data={"percent_complete": 50})
        partially_done = await report_assessment()
        assert partially_done["remaining_effort_minutes"] == 120
        assert partially_done["unallocated_minutes"] == 72

        competing_path = f"/commitments/{competing['id']}"
        await request("PATCH", competing_path + "/progress", data={"percent_complete": 10})
        obsolete = await request("POST", competing_path + "/obe")
        assert obsolete["status"] == "OBE" and obsolete["percent_complete"] == 10
        assert obsolete["due_at"] == competing["due_at"]
        assert obsolete["capture_id"] == source["id"] and obsolete["completed_at"] is None
        assert await request("POST", competing_path + "/obe") == obsolete
        assert await request("GET", "/commitments", query={"status": "OBE"}) == [obsolete]
        await request("POST", competing_path + "/complete", 409)
        await request("POST", competing_path + "/cancel", 409)
        recovered = await report_assessment()
        assert recovered["classification"] == "ON_HORIZON"
        assert recovered["attention_date"] == "2026-12-10" and recovered["unallocated_minutes"] == 0

        before_cancel = (await request("GET", "/scan"))["totals"]["fixed_occupied_minutes"]
        await request("POST", f"/commitments/{appointment['id']}/cancel")
        after_cancel = (await request("GET", "/scan"))["totals"]["fixed_occupied_minutes"]
        assert before_cancel - after_cancel == 420
        assert (await report_assessment())["allocated_minutes"] == 120
        await request("POST", report_path + "/complete")
        completed = await report_assessment()
        assert completed["classification"] == "COMPLETED" and completed["allocated_minutes"] is None
        await request("POST", report_path + "/obe", 409)
        schema = await request("GET", "/openapi.json")
        assert "/scan" in schema["paths"] and "/commitments/{commitment_id}/obe" in schema["paths"]
        return competing["id"]

    identifier = asyncio.run(check())
    engine.dispose()
    with session_scope(sessions) as session:
        assert ReadyRoomService(session, lambda: AS_OF).get_commitment(identifier).status == "OBE"


def test_scan_ignores_metadata_changes_and_counts_meaningful_edits(database):
    engine, config = database
    command.upgrade(config, "head")
    with session_scope(create_session_factory(engine)) as session:
        old_time = AS_OF - timedelta(days=10)
        service = ReadyRoomService(session, lambda: old_time)
        item = service.create_commitment(
            CommitmentCreate(
                title="Undated task",
                commitment_type="FLEXIBLE",
                estimated_effort_minutes=30,
            )
        )
        service.clock = lambda: AS_OF
        scan_service = ScanService(service, lambda: AS_OF)
        with engine.begin() as connection:
            connection.execute(
                update(Commitment).where(Commitment.id == item.id).values(updated_at=AS_OF)
            )
        assert scan_service.scan().assessments[0].classification == "REVIEW"
        service.edit_commitment(item.id, CommitmentPatch(title=item.title))
        assert scan_service.scan().assessments[0].classification == "REVIEW"
        service.edit_commitment(item.id, CommitmentPatch(description="Reviewed and clarified"))
        assert scan_service.scan().assessments[0].classification == "UNDATED"


def test_attention_migration_retains_legacy_edits_and_rejects_lossy_downgrade(database):
    engine, config = database
    command.upgrade(config, "0003_ready_room")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "INSERT INTO commitments (id, title, commitment_type, estimated_effort_minutes, importance, status, created_at, updated_at) "
            "VALUES (1, 'Legacy task', 'FLEXIBLE', 60, 'NORMAL', 'OPEN', '2026-11-21', '2026-12-05')"
        )
    command.upgrade(config, "head")
    with session_scope(create_session_factory(engine)) as session:
        service = ReadyRoomService(session, lambda: AS_OF)
        item = service.get_commitment(1)
        assert item.last_user_update_at == datetime(2026, 12, 5, tzinfo=UTC)
        assert service.mark_commitment_obe(1).status == "OBE"
    with pytest.raises(RuntimeError, match="OBE commitments"):
        command.downgrade(config, "0003_ready_room")
    with engine.connect() as connection:
        assert connection.scalar(select(Commitment.status)) == "OBE"

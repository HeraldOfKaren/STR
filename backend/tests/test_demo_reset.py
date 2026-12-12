from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from secrets import token_urlsafe
from zoneinfo import ZoneInfo

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import URL
from sqlalchemy.exc import IntegrityError

from backend.src.api.capture import get_capture_extraction
from backend.src.capture_contracts import ExtractionResult
from backend.src.contracts import (
    CaptureCreate,
    CommitmentCreate,
    CommitmentFilters,
    PreferencesPatch,
    RecurrenceCreate,
)
from backend.src.database.engine import create_database_engine
from backend.src.database.session import create_session_factory
from backend.src.main import app
from backend.src.models import Capture, Commitment, Preferences, Recurrence
from backend.src.services.capture import CaptureExtraction, CaptureLimits
from backend.src.services.ready_room import ReadyRoomService
from backend.src.services.seed import first_friday_after

CONFIRM = {"confirmation": "reset-demo-data"}
FRIDAY = date(2026, 12, 18)
REFERENCE = datetime(2026, 12, 18, 3, tzinfo=UTC)  # Thursday evening in Denver.


@pytest.fixture
def database(tmp_path, monkeypatch):
    url = URL.create("sqlite", database=(tmp_path / "reset.db").as_posix())
    monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
    monkeypatch.delenv("DEMO_RESET_ENABLED", raising=False)
    monkeypatch.setenv("ACCESS_CONTROL_ENABLED", "false")
    monkeypatch.delenv("DEMO_APP_ORIGIN", raising=False)
    command.upgrade(Config(str(Path(__file__).resolve().parents[1] / "alembic.ini")), "head")
    engine = create_database_engine(url)
    try:
        yield engine, create_session_factory(engine)
    finally:
        engine.dispose()


@pytest.fixture
def web(database):
    @asynccontextmanager
    async def lifespan(_application):
        async with app.router.lifespan_context(app):
            yield

    application = FastAPI(lifespan=lifespan)
    application.mount("/api", app)
    return application


@pytest.mark.parametrize("offset", range(1, 8))
def test_first_friday_strictly_after_each_weekday(offset):
    assert first_friday_after(FRIDAY - timedelta(days=offset)) == FRIDAY


@pytest.mark.parametrize(
    ("start", "expected"),
    [(date(2026, 11, 30), date(2026, 12, 4)), (date(2026, 12, 31), date(2027, 1, 1))],
)
def test_friday_crosses_calendar_boundaries(start, expected):
    assert first_friday_after(start) == expected


def workload(service):
    items = service.list_commitments(CommitmentFilters())
    recurrences = service.list_recurrences()
    recurrence_names = {item.id: item.title for item in recurrences}
    snapshots = {}
    for item in items:
        identity = (item.title, item.occurrence_date)
        assert identity not in snapshots
        source = service.get_capture(item.capture_id).source_text if item.capture_id else None
        snapshots[identity] = (
            item.model_dump(
                exclude={"id", "capture_id", "recurrence_id", "created_at", "updated_at"}
            ),
            source,
            recurrence_names.get(item.recurrence_id),
        )
    return snapshots


def test_reset_removes_owned_work_and_preserves_preferences_and_seed(database):
    _, factory = database
    with factory() as session:
        service = ReadyRoomService(session, lambda: REFERENCE)
        service.initialize()
        prefs = service.update_preferences(
            PreferencesPatch(
                display_name="Reviewer",
                timezone="America/Denver",
                workday_start=time(7),
                workday_end=time(18),
                working_days=[1, 3, 5],
                capacity_reserve_percent=37,
            )
        )
        custom = service.create_capture(CaptureCreate(source_type="NOTE", source_text="Temporary"))
        identifiers = []
        for action in ("active", "complete", "cancel", "obe"):
            item = service.create_commitment(
                CommitmentCreate(
                    title=f"Temporary {action}",
                    commitment_type="FLEXIBLE",
                    estimated_effort_minutes=20,
                    capture_id=custom.id,
                )
            )
            identifiers.append(item.id)
            if action == "complete":
                service.update_progress(item.id, 100)
            if action == "cancel":
                service.cancel_commitment(item.id)
            if action == "obe":
                service.mark_commitment_obe(item.id)
        service.create_recurrence(
            RecurrenceCreate(
                title="Temporary brief",
                commitment_type="FIXED",
                frequency="WEEKLY",
                anchor_date=FRIDAY,
                local_time=time(10),
                duration_minutes=20,
            )
        )
        result = service.reset_demo_workload()
        assert result.anchor_date == FRIDAY  # UTC date is already Friday.
        assert result.captures == 2 and result.recurrences == 3
        restored = workload(service)
        assert len(restored) == result.commitments
        assert not any(title.startswith("Temporary") for title, _ in restored)
        report = restored["Prepare the Friday administrative report", None][0]
        assert report["due_at"] == datetime(2026, 12, 18, 16, tzinfo=UTC)
        signoff, source, _ = restored["Maintenance documentation sign-off", None]
        assert signoff["percent_complete"] == 35 and source.startswith("Fictional admin email")
        assert sum(item["status"] == "COMPLETED" for item, _, _ in restored.values()) == 3
        assert service.get_preferences() == prefs
        assert not any(
            item.id in identifiers for item in service.list_commitments(CommitmentFilters())
        )
        with session.begin():
            assert session.get(Capture, custom.id) is None
        assert service.reset_demo_workload() == result
        assert workload(service) == restored


def test_reset_keeps_local_seed_times_across_daylight_saving(database):
    _, factory = database
    now = datetime(2026, 3, 6, 16, tzinfo=UTC)
    with factory() as session:
        service = ReadyRoomService(session, lambda: now)
        assert service.reset_demo_workload().anchor_date == date(2026, 3, 13)
        items = service.list_commitments(CommitmentFilters())
        report = next(item for item in items if item.title.startswith("Prepare the Friday"))
        prior = next(item for item in items if item.title == "Filed the prior office summary")
        assert report.due_at == datetime(2026, 3, 13, 15, tzinfo=UTC)
        assert prior.completed_at == datetime(2026, 3, 6, 21, tzinfo=UTC)
        assert report.due_at.astimezone(ZoneInfo("America/Denver")).hour == 9


def test_generation_failure_rolls_back_deletions_and_insertions(database):
    engine, factory = database

    def snapshot():
        with engine.connect() as connection:
            return [
                connection.execute(select(model.__table__).order_by(model.id)).all()
                for model in (Commitment, Capture, Recurrence, Preferences)
            ]

    with factory() as session:
        service = ReadyRoomService(session, lambda: REFERENCE)
        service.initialize()
        before = snapshot()
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TRIGGER fail_generation BEFORE INSERT ON commitments "
                "WHEN NEW.recurrence_id IS NOT NULL "
                "BEGIN SELECT RAISE(ABORT, 'forced generation failure'); END"
            )
        with pytest.raises(IntegrityError, match="forced generation failure"):
            service.reset_demo_workload()
        assert snapshot() == before


def test_concurrent_resets_serialize(database):
    _, factory = database

    def reset():
        with factory() as session:
            return ReadyRoomService(session, lambda: REFERENCE).reset_demo_workload()

    with ThreadPoolExecutor(2) as pool:
        first, second = pool.map(lambda _: reset(), range(2))
    assert first == second
    with factory() as session:
        service = ReadyRoomService(session, lambda: REFERENCE)
        assert len(workload(service)) == first.commitments


def test_reset_enabled_and_explicit_confirmation(web, monkeypatch):
    with TestClient(web, base_url="http://localhost") as client:
        before = client.get("/api/commitments").json()
        assert client.get("/api/demo/capabilities").json() == {"reset_enabled": False}
        assert client.post("/api/demo/reset", json=CONFIRM).status_code == 403
        monkeypatch.setenv("DEMO_RESET_ENABLED", "true")
        assert client.get("/api/demo/capabilities").json() == {"reset_enabled": True}
        assert client.get("/api/demo/reset").status_code == 405
        for body in ({}, {"confirmation": True}, {"confirmation": "reset"}):
            assert client.post("/api/demo/reset", json=body).status_code == 422
        assert (
            client.post(
                "/api/demo/reset", json=CONFIRM, headers={"Origin": "https://other.example"}
            ).status_code
            == 403
        )
        assert client.get("/api/commitments").json() == before
        assert (
            client.post(
                "/api/demo/reset", json=CONFIRM, headers={"Origin": "http://localhost"}
            ).status_code
            == 200
        )


def test_reset_preserves_session_ai_budget_and_counter(web, monkeypatch):
    class EmptyProvider:
        def extract(self, _source, _context):
            return ExtractionResult(proposals=[], uncertainties=[])

    extraction = CaptureExtraction(
        enabled=True, provider=EmptyProvider(), limits=CaptureLimits(max_requests=1)
    )
    monkeypatch.setitem(app.dependency_overrides, get_capture_extraction, lambda: extraction)
    monkeypatch.setenv("DEMO_RESET_ENABLED", "true")
    monkeypatch.setenv("ACCESS_CONTROL_ENABLED", "true")
    monkeypatch.setenv("DEMO_APP_ORIGIN", "https://ready-room.example")
    monkeypatch.setenv("SESSION_COOKIE_SECURE", "true")
    code = token_urlsafe(24)
    monkeypatch.setenv("DEMO_ACCESS_CODE", code)
    monkeypatch.setenv("SESSION_SIGNING_KEY", token_urlsafe(48))
    with TestClient(web, base_url="https://ready-room.example") as client:
        assert client.post("/api/demo/reset", json=CONFIRM).status_code == 401
        assert client.get("/api/demo/capabilities").status_code == 401
        assert client.post("/api/auth/login", json={"access_code": code}).status_code == 200
        assert client.post("/api/counter/increment").json() == {"value": 1}
        source = {"source_type": "NOTE", "source_text": "Fictional update only"}
        assert client.post("/api/capture/extract", json=source).status_code == 200
        result = client.post("/api/demo/reset", json=CONFIRM)
        assert result.status_code == 200 and "set-cookie" not in result.headers
        assert client.get("/api/auth/status").json()["authenticated"] is True
        assert client.post("/api/capture/extract", json=source).status_code == 429
        assert client.get("/api/counter").json() == {"value": 1}

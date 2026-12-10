import asyncio
import json
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from urllib.parse import urlencode

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from pydantic import ValidationError
from sqlalchemy import inspect, select, update
from sqlalchemy.engine import URL
from sqlalchemy.exc import IntegrityError

from backend.src.contracts import (
    CaptureCreate,
    CommitmentCreate,
    CommitmentFilters,
    CommitmentPatch,
    PreferencesPatch,
    RecurrenceCreate,
    RecurrencePatch,
)
from backend.src.database.engine import create_database_engine
from backend.src.database.session import create_session_factory, session_scope
from backend.src.domain import (
    CommitmentStatus,
    CommitmentType,
    Frequency,
    InvalidChange,
    InvalidInput,
)
from backend.src.main import app
from backend.src.models import Commitment, DemoCounter
from backend.src.services.ready_room import ReadyRoomService
from backend.src.services.recurrence import occurrence_dates

REFERENCE = datetime(2026, 12, 9, 16, tzinfo=UTC)


@pytest.fixture
def database(tmp_path, monkeypatch):
    url = URL.create("sqlite", database=(tmp_path / "ready-room.db").as_posix())
    monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    engine = create_database_engine(url)
    try:
        yield engine, config
    finally:
        engine.dispose()


@pytest.fixture
def service(database):
    engine, config = database
    command.upgrade(config, "head")
    with session_scope(create_session_factory(engine)) as session:
        yield ReadyRoomService(session, clock=lambda: REFERENCE)


def flexible(**changes):
    return CommitmentCreate.model_validate(
        {
            "title": "File administrative notes",
            "commitment_type": "FLEXIBLE",
            "estimated_effort_minutes": 61,
            **changes,
        }
    )


def daily(**changes):
    return RecurrenceCreate.model_validate(
        {
            "title": "Daily paperwork",
            "commitment_type": "FLEXIBLE",
            "estimated_effort_minutes": 15,
            "frequency": "DAILY",
            "anchor_date": REFERENCE.date(),
            "local_time": time(9),
            **changes,
        }
    )


@pytest.mark.parametrize(
    "data",
    [
        {"title": "Unknown interval", "commitment_type": "FIXED"},
        {
            "title": "Reversed interval",
            "commitment_type": "FIXED",
            "start_at": "2026-12-10T12:00Z",
            "end_at": "2026-12-10T11:00Z",
        },
        {
            "title": "Missing offset",
            "commitment_type": "FIXED",
            "start_at": "2026-12-10T10:00",
            "end_at": "2026-12-10T11:00",
        },
        {"title": "Unknown effort", "commitment_type": "FLEXIBLE"},
        {"title": "Zero effort", "commitment_type": "FLEXIBLE", "estimated_effort_minutes": 0},
    ],
)
def test_invalid_commitment_shapes(data):
    with pytest.raises(ValidationError):
        CommitmentCreate.model_validate(data)


def test_commitment_lifecycle_and_remaining_effort(service):
    item = service.create_commitment(flexible())
    assert item.due_at is None
    assert item.remaining_effort_minutes == 61
    assert service.get_commitment(item.id) == item
    service.clock = lambda: REFERENCE + timedelta(hours=1)
    assert service.get_commitment(item.id).percent_complete == 0
    progress = service.update_progress(item.id, 25)
    assert progress.status == CommitmentStatus.IN_PROGRESS
    assert progress.remaining_effort_minutes == 46
    assert progress.progress_updated_at == service.clock()
    completed = service.update_progress(item.id, 100)
    assert completed.status == CommitmentStatus.COMPLETED
    assert completed.remaining_effort_minutes == 0
    assert completed.completed_at == service.clock()
    assert service.update_progress(item.id, 100) == completed
    with pytest.raises(InvalidChange):
        service.cancel_commitment(item.id)

    second = service.create_commitment(flexible())
    service.update_progress(second.id, 20)
    cancelled = service.cancel_commitment(second.id)
    assert (cancelled.status, cancelled.percent_complete, cancelled.completed_at) == (
        CommitmentStatus.CANCELLED,
        20,
        None,
    )
    assert service.get_commitment(second.id) == cancelled
    with pytest.raises(InvalidChange):
        service.update_progress(second.id, 100)


def test_edit_search_filter_and_capture_provenance(service):
    original = "Fictional admin email\n  Preserve this spacing.  "
    capture = service.create_capture(CaptureCreate(source_type="EMAIL", source_text=original))
    assert service.get_capture(capture.id).source_text == original
    flexible_item = service.create_commitment(
        flexible(
            capture_id=capture.id,
            description="Local OFFICE records",
            due_at="2026-12-11T09:00-07:00",
        )
    )
    undated = service.create_commitment(flexible(capture_id=capture.id, title="Other office task"))
    fixed = service.create_commitment(
        CommitmentCreate(
            title="Office appointment",
            commitment_type=CommitmentType.FIXED,
            start_at="2026-12-11T08:00-07:00",
            end_at="2026-12-11T10:00-07:00",
        )
    )
    assert flexible_item.due_at == datetime(2026, 12, 11, 16, tzinfo=UTC)
    assert fixed.remaining_effort_minutes is None
    assert service.get_commitment(undated.id).capture_id == flexible_item.capture_id == capture.id
    assert [item.id for item in service.list_commitments(CommitmentFilters(search="office"))] == [
        fixed.id,
        flexible_item.id,
        undated.id,
    ]
    filters = CommitmentFilters(
        search="office",
        commitment_type="FLEXIBLE",
        status="OPEN",
        from_at="2026-12-11T16:00Z",
        to_at="2026-12-11T17:00Z",
    )
    assert [item.id for item in service.list_commitments(filters)] == [flexible_item.id]
    assert fixed in service.list_commitments(
        CommitmentFilters(from_at=filters.from_at, to_at=filters.to_at)
    )
    edited = service.edit_commitment(
        flexible_item.id, CommitmentPatch(due_at=None, title="Revised")
    )
    assert edited.title == "Revised" and edited.due_at is None
    with pytest.raises(InvalidInput, match="Capture"):
        service.edit_commitment(undated.id, CommitmentPatch(capture_id=1000))


@pytest.mark.parametrize(
    "changes",
    [
        {"percent_complete": 101},
        {"percent_complete": 50},
        {"status": "COMPLETED", "percent_complete": 100},
        {"capture_id": 1000},
        {"estimated_effort_minutes": None},
    ],
)
def test_database_rejects_invalid_commitment_records(database, service, changes):
    engine, _ = database
    item = service.create_commitment(flexible())
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(update(Commitment).where(Commitment.id == item.id).values(**changes))


@pytest.mark.parametrize(
    ("frequency", "anchor", "first", "expected"),
    [
        (
            Frequency.DAILY,
            date(2026, 12, 9),
            date(2026, 12, 1),
            [date(2026, 12, 9) + timedelta(days=i) for i in range(22)],
        ),
        (
            Frequency.WEEKLY,
            date(2026, 12, 7),
            date(2026, 12, 9),
            [date(2026, 12, 14) + timedelta(days=7 * i) for i in range(4)],
        ),
        (Frequency.MONTHLY, date(2028, 1, 31), date(2028, 2, 1), [date(2028, 2, 29)]),
        (Frequency.MONTHLY, date(2028, 1, 31), date(2028, 3, 3), [date(2028, 3, 31)]),
        (Frequency.QUARTERLY, date(2026, 1, 31), date(2026, 4, 1), [date(2026, 4, 30)]),
    ],
)
def test_occurrence_calendar(frequency, anchor, first, expected):
    assert list(occurrence_dates(anchor, frequency, first)) == expected


def test_recurrence_edits_and_deactivation_preserve_occurrences(database, service):
    engine, _ = database
    recurrence = service.create_recurrence(daily())
    initial = service.list_commitments(CommitmentFilters())
    assert len(initial) == 30
    assert initial[0].due_at == REFERENCE
    assert service.generate_recurrence(recurrence.id) == 0
    completed = service.update_progress(initial[0].id, 100)
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(
            Commitment.__table__.insert().values(
                title="duplicate",
                commitment_type="FLEXIBLE",
                importance="NORMAL",
                estimated_effort_minutes=15,
                recurrence_id=recurrence.id,
                occurrence_date=initial[0].occurrence_date,
            )
        )
    service.edit_recurrence(
        recurrence.id, RecurrencePatch(title="Revised recurrence", active=False)
    )
    service.clock = lambda: REFERENCE + timedelta(days=4)
    assert service.generate_recurrence(recurrence.id) == 0
    assert service.get_commitment(completed.id) == completed
    assert len(service.list_commitments(CommitmentFilters())) == 30
    service.edit_recurrence(recurrence.id, RecurrencePatch(active=True))
    all_items = service.list_commitments(CommitmentFilters())
    assert len(all_items) == 34
    assert sum(item.title == "Revised recurrence" for item in all_items) == 4
    assert service.get_commitment(completed.id) == completed


def test_inactive_fixed_recurrence_generates_zoned_interval_on_activation(service):
    recurrence = service.create_recurrence(
        daily(
            active=False,
            commitment_type="FIXED",
            duration_minutes=45,
            estimated_effort_minutes=None,
            frequency="WEEKLY",
            local_time=time(8, 30),
        )
    )
    assert service.list_commitments(CommitmentFilters()) == []
    service.edit_recurrence(recurrence.id, RecurrencePatch(active=True))
    item = service.list_commitments(CommitmentFilters())[0]
    assert item.due_at is None
    assert item.start_at == datetime(2026, 12, 9, 15, 30, tzinfo=UTC)
    assert item.end_at - item.start_at == timedelta(minutes=45)


def test_preferences_validation_and_update(service):
    defaults = service.get_preferences()
    assert defaults.display_name == "Maverick"
    assert defaults.timezone == "America/Denver"
    assert (defaults.workday_start, defaults.workday_end) == (time(8), time(17))
    assert defaults.working_days == [0, 1, 2, 3, 4]
    assert defaults.capacity_reserve_percent == 20
    with pytest.raises(ValidationError, match="IANA"):
        PreferencesPatch(timezone="Unknown/Zone")
    with pytest.raises(InvalidInput, match="unique"):
        service.update_preferences(PreferencesPatch(working_days=[1, 1]))
    with pytest.raises(InvalidInput, match="later"):
        service.update_preferences(PreferencesPatch(workday_end=time(7)))
    updated = service.update_preferences(
        PreferencesPatch(display_name="Demo user", timezone="UTC", working_days=[0, 2])
    )
    assert service.get_preferences() == updated


def test_seed_is_repeatable_preserves_changes_and_covers_demo(service):
    service.initialize()
    items = service.list_commitments(CommitmentFilters())
    titles = {item.title for item in items}
    assert {
        "Monday morning brief",
        "Friday status roll-up",
        "Quarterly currency paperwork",
    } <= titles
    assert sum(item.status == CommitmentStatus.COMPLETED for item in items) >= 3
    assert any(item.status == CommitmentStatus.IN_PROGRESS for item in items)
    assert any(
        item.commitment_type == CommitmentType.FLEXIBLE and item.due_at is None for item in items
    )
    report = next(item for item in items if item.estimated_effort_minutes == 240)
    assert report.due_at == datetime(2026, 12, 11, 16, tzinfo=UTC)
    signoff = next(item for item in items if item.title == "Maintenance documentation sign-off")
    assert service.get_capture(signoff.capture_id).source_type == "EMAIL"
    modified = service.edit_commitment(report.id, CommitmentPatch(title="Keep my edit"))
    service.initialize()
    assert len(service.list_commitments(CommitmentFilters())) == len(items)
    assert service.get_commitment(report.id) == modified


def test_seed_skips_existing_workload(service):
    item = service.create_commitment(flexible())
    service.initialize()
    assert service.list_commitments(CommitmentFilters()) == [item]


def test_upgrade_and_downgrade_preserve_counter(database):
    engine, config = database
    command.upgrade(config, "0002_demo_counter")
    with engine.begin() as connection:
        connection.execute(update(DemoCounter).values(value=7))
    command.upgrade(config, "head")
    assert {"commitments", "captures", "recurrences", "preferences"} <= set(
        inspect(engine).get_table_names()
    )
    command.check(config)
    command.downgrade(config, "0002_demo_counter")
    assert not inspect(engine).has_table("commitments")
    with engine.connect() as connection:
        assert connection.scalar(select(DemoCounter.value)) == 7


def test_ready_room_api(database):
    _, config = database
    command.upgrade(config, "head")
    web = FastAPI()
    web.mount("/api", app)

    async def request(method, path, expected, data=None, query=None):
        messages = []

        async def receive():
            return {"type": "http.request", "body": json.dumps(data).encode() if data else b""}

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
                "query_string": urlencode(query or {}).encode(),
                "headers": [(b"content-type", b"application/json")],
            },
            receive,
            send,
        )
        response, body = messages
        result = json.loads(body["body"])
        assert response["status"] == expected, result
        return result

    async def check():
        async with app.router.lifespan_context(app):
            await request(
                "POST", "/api/commitments", 422, {"title": "Invalid", "commitment_type": "FIXED"}
            )
            capture = await request(
                "POST",
                "/api/captures",
                201,
                {"source_type": "MANUAL", "source_text": "Keep the original."},
            )
            item = await request(
                "POST",
                "/api/commitments",
                201,
                {
                    "title": "Unique API test",
                    "commitment_type": "FLEXIBLE",
                    "estimated_effort_minutes": 60,
                    "capture_id": capture["id"],
                },
            )
            path = f"/api/commitments/{item['id']}"
            assert await request("GET", path, 200) == item
            await request("GET", "/api/commitments/999999", 404)
            await request("PATCH", path, 422, {"estimated_effort_minutes": None})
            await request("PATCH", path + "/progress", 422, {"percent_complete": 101})
            updated = await request("PATCH", path + "/progress", 200, {"percent_complete": 25})
            matches = await request(
                "GET",
                "/api/commitments",
                200,
                query={"search": "Unique API", "status": "IN_PROGRESS"},
            )
            assert matches == [updated] and updated["remaining_effort_minutes"] == 45
            await request(
                "GET",
                "/api/commitments",
                422,
                query={"from_at": "2026-12-12T00:00Z", "to_at": "2026-12-11T00:00Z"},
            )
            assert (await request("POST", path + "/complete", 200))["status"] == "COMPLETED"
            await request("POST", path + "/cancel", 409)
            recurrence = await request(
                "POST",
                "/api/recurrences",
                201,
                {
                    "title": "Weekly review",
                    "commitment_type": "FLEXIBLE",
                    "frequency": "WEEKLY",
                    "estimated_effort_minutes": 20,
                    "anchor_date": "2026-12-01",
                    "local_time": "14:00",
                },
            )
            recurrence_path = f"/api/recurrences/{recurrence['id']}"
            assert (await request("PATCH", recurrence_path, 200, {"active": False}))[
                "active"
            ] is False
            assert await request("POST", recurrence_path + "/generate", 200) == {"generated": 0}
            assert (await request("GET", "/api/preferences", 200))["display_name"] == "Maverick"
            await request("PATCH", "/api/preferences", 422, {"workday_end": "07:00"})
            schema = await request("GET", "/api/openapi.json", 200)
            assert {"/commitments", "/recurrences", "/captures", "/preferences"} <= schema[
                "paths"
            ].keys()

    asyncio.run(check())

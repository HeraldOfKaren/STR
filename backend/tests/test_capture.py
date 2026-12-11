import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import httpx2
import pytest
from alembic import command
from alembic.config import Config
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from openai import OpenAI
from sqlalchemy import select
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session

from backend.src.api.capture import get_capture_extraction
from backend.src.api.dependencies import get_db_session
from backend.src.api.ready_room import get_service
from backend.src.api.scan import get_scan_clock
from backend.src.capture_contracts import ExtractionResult
from backend.src.contracts import PreferencesPatch
from backend.src.database.engine import create_database_engine
from backend.src.database.session import create_session_factory
from backend.src.main import app
from backend.src.models import Capture, Commitment, Preferences, Recurrence
from backend.src.services import capture
from backend.src.services.capture import CaptureExtraction, CaptureLimits, OpenAIExtractionProvider
from backend.src.services.ready_room import ReadyRoomService

MONDAY = datetime(2026, 12, 7, 15, tzinfo=UTC)
APPOINTMENT = "Please attend the administrative review on Thursday from 10:00 until 17:00."
INVENTORY = (
    "Also, please prepare an updated equipment inventory by Thursday morning. "
    "Allow approximately two hours for that work."
)
EMAIL = {
    "source_type": "EMAIL",
    "source_text": f"Subject: Thursday administrative review\n\nMaverick,\n\n{APPOINTMENT}\n\n"
    f"{INVENTORY}\n\nThanks.\n",
}
NOTE = {"source_type": "NOTE", "source_text": "Update the equipment checklist."}


def proposal(**fields):
    return {
        "title": "Update equipment checklist",
        "description": None,
        "commitment_type": "FLEXIBLE",
        "start_at": None,
        "end_at": None,
        "due_at": None,
        "estimated_effort_minutes": 30,
        "importance": "NORMAL",
        "source_excerpt": NOTE["source_text"],
        "effort_is_estimated": True,
        "uncertainties": ["Effort estimated at 30 minutes."],
        **fields,
    }


def email_proposals():
    return [
        proposal(
            title="Attend administrative review",
            commitment_type="FIXED",
            start_at="2026-12-10T10:00:00-07:00",
            end_at="2026-12-10T17:00:00-07:00",
            estimated_effort_minutes=420,
            source_excerpt=APPOINTMENT,
            effort_is_estimated=False,
            uncertainties=[],
        ),
        proposal(
            title="Prepare updated equipment inventory",
            due_at="2026-12-10T12:00:00-07:00",
            estimated_effort_minutes=120,
            source_excerpt=INVENTORY,
            effort_is_estimated=False,
            uncertainties=["Thursday morning has no exact cutoff. Noon is tentative."],
        ),
    ]


class StubProvider:
    def __init__(self, *proposals, uncertainties=()):
        self.result = ExtractionResult(proposals=list(proposals), uncertainties=list(uncertainties))
        self.calls = []

    def extract(self, source, context):
        self.calls.append((source, context))
        return self.result


@pytest.fixture
def api(tmp_path, monkeypatch):
    url = URL.create("sqlite", database=(tmp_path / "capture.db").as_posix())
    monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "head")
    engine = create_database_engine(url)
    sessions = create_session_factory(engine)
    with sessions() as session:
        ReadyRoomService(session).update_preferences(PreferencesPatch())

    def fixed_service(session: Annotated[Session, Depends(get_db_session)]):
        return ReadyRoomService(session, lambda: MONDAY)

    monkeypatch.setattr(app.state, "session_factory", sessions, raising=False)
    monkeypatch.setitem(app.dependency_overrides, get_service, fixed_service)
    monkeypatch.setitem(app.dependency_overrides, get_scan_clock, lambda: lambda: MONDAY)
    monkeypatch.setitem(
        app.dependency_overrides, get_capture_extraction, lambda: CaptureExtraction(enabled=False)
    )
    web = FastAPI()
    web.mount("/api", app)
    try:
        with TestClient(web) as client:
            yield client, engine
    finally:
        engine.dispose()


def use_extraction(monkeypatch, *, enabled=True, provider=None, limits=None):
    extraction = CaptureExtraction(enabled=enabled, provider=provider, limits=limits)
    monkeypatch.setitem(app.dependency_overrides, get_capture_extraction, lambda: extraction)


def snapshot(engine):
    with engine.connect() as connection:
        return [
            connection.execute(select(model.__table__).order_by(model.id)).all()
            for model in (Capture, Commitment, Preferences, Recurrence)
        ]


def test_note_extraction_suggests_effort_without_inventing_deadline(api, monkeypatch):
    client, engine = api
    provider = StubProvider(proposal())
    use_extraction(monkeypatch, provider=provider)
    assert client.get("/api/capture/capabilities").json() == {"available": True}
    before = snapshot(engine)
    response = client.post("/api/capture/extract", json=NOTE)
    assert response.status_code == 200
    assert response.json() == {
        "outcome": "PROPOSALS_FOUND",
        "proposals": [proposal()],
        "uncertainties": [],
    }
    assert snapshot(engine) == before


def test_email_review_confirmation_preserves_source_and_recalculates_scan(api, monkeypatch):
    client, engine = api
    provider = StubProvider(*email_proposals())
    use_extraction(monkeypatch, provider=provider)
    initial_scan = client.get("/api/scan").json()
    before = snapshot(engine)
    extracted = client.post("/api/capture/extract", json=EMAIL)
    assert extracted.status_code == 200
    fixed, flexible = extracted.json()["proposals"]
    assert fixed["start_at"] == "2026-12-10T17:00:00Z"
    assert fixed["end_at"] == "2026-12-11T00:00:00Z"
    assert flexible["estimated_effort_minutes"] == 120
    assert flexible["effort_is_estimated"] is False and flexible["uncertainties"]
    assert snapshot(engine) == before
    source, context = provider.calls[0]
    assert source.model_dump(mode="json") == EMAIL
    assert context == capture.ExtractionContext(MONDAY, "America/Denver", "Maverick")

    use_extraction(monkeypatch, enabled=False)
    flexible.update(title="Review and update inventory", due_at="2026-12-10T09:00:00-07:00")
    response = client.post("/api/capture/confirm", json={**EMAIL, "proposals": [fixed, flexible]})
    assert response.status_code == 201, response.text
    appointment, inventory = response.json()
    assert appointment["capture_id"] == inventory["capture_id"]
    assert inventory["title"] == "Review and update inventory"
    assert inventory["due_at"] == "2026-12-10T16:00:00Z"
    provenance = client.get(f"/api/captures/{appointment['capture_id']}").json()
    assert {field: provenance[field] for field in EMAIL} == EMAIL
    scan = client.get("/api/scan").json()
    assessments = {row["commitment_id"]: row for row in scan["assessments"]}
    assert assessments[inventory["id"]]["remaining_effort_minutes"] == 120
    assert (
        scan["totals"]["fixed_occupied_minutes"] - initial_scan["totals"]["fixed_occupied_minutes"]
        == 420
    )


def test_empty_result_and_incomplete_appointment(api, monkeypatch):
    client, engine = api
    before = snapshot(engine)
    use_extraction(monkeypatch, provider=StubProvider())
    result = client.post(
        "/api/capture/extract", json={"source_type": "EMAIL", "source_text": "For awareness only."}
    )
    assert result.json() == {
        "outcome": "NO_ACTIONABLE_COMMITMENTS",
        "proposals": [],
        "uncertainties": [],
    }
    ambiguous = "Attend the review next Friday."
    use_extraction(
        monkeypatch,
        provider=StubProvider(
            proposal(commitment_type="FIXED", source_excerpt=ambiguous, uncertainties=["No time."]),
            uncertainties=["The intended Friday needs review."],
        ),
    )
    source = {"source_type": "NOTE", "source_text": ambiguous}
    result = client.post("/api/capture/extract", json=source).json()
    assert result["uncertainties"] == ["The intended Friday needs review."]
    assert result["proposals"][0]["start_at"] is None
    assert result["proposals"][0]["end_at"] is None
    response = client.post(
        "/api/capture/confirm", json={**source, "proposals": result["proposals"]}
    )
    assert response.status_code == 422
    assert snapshot(engine) == before


def test_disabled_missing_configuration_and_manual_creation(api, monkeypatch):
    client, _ = api
    monkeypatch.delenv("AI_CAPTURE_ENABLED", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    for setting, detail in (("false", "disabled"), ("true", "configuration")):
        monkeypatch.setenv("AI_CAPTURE_ENABLED", setting)
        extraction = CaptureExtraction.from_environment()
        monkeypatch.setitem(app.dependency_overrides, get_capture_extraction, lambda: extraction)
        assert client.get("/api/capture/capabilities").json() == {"available": False}
        response = client.post("/api/capture/extract", json=NOTE)
        assert response.status_code == 503
        assert detail in response.json()["detail"]
    assert (
        client.post(
            "/api/commitments",
            json={"title": "Manual", "commitment_type": "FLEXIBLE", "estimated_effort_minutes": 30},
        ).status_code
        == 201
    )


def test_input_limits_and_validation_errors_exclude_payload(api, monkeypatch):
    client, _ = api
    provider = StubProvider()
    use_extraction(monkeypatch, provider=provider)
    for data in (
        {**NOTE, "source_text": "private text" * 1000},
        {**NOTE, "source_text": "   "},
        {**NOTE, "source_type": "MANUAL"},
    ):
        response = client.post("/api/capture/extract", json=data)
        assert response.status_code == 422
        assert "private text" not in response.text
        assert all("input" not in error for error in response.json()["detail"])
    assert not provider.calls
    response = client.post("/api/capture/extract", json={**NOTE, "source_text": "x" * 8000})
    assert response.status_code == 200
    for proposals in ([], [proposal()] * 11):
        response = client.post("/api/capture/confirm", json={**NOTE, "proposals": proposals})
        assert response.status_code == 422


def test_atomic_rollback_for_validation_and_persistence_failure(api, caplog):
    client, engine = api
    before = snapshot(engine)
    original, second = email_proposals()
    invalid = {**second, "estimated_effort_minutes": 0}
    response = client.post("/api/capture/confirm", json={**EMAIL, "proposals": [original, invalid]})
    assert response.status_code == 422
    assert snapshot(engine) == before
    # Fail the second insert in SQLite after the first insert and capture have been flushed.
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TRIGGER fail_inventory BEFORE INSERT ON commitments "
            "WHEN NEW.title = 'Prepare updated equipment inventory' "
            "BEGIN SELECT RAISE(ABORT, 'private database message'); END"
        )
    response = client.post("/api/capture/confirm", json={**EMAIL, "proposals": [original, second]})
    assert response.status_code == 503
    assert "private database message" not in response.text + caplog.text
    assert APPOINTMENT not in response.text + caplog.text
    assert snapshot(engine) == before


def test_rate_limit_is_shared_across_concurrent_requests_and_lifetime(api, monkeypatch):
    client, _ = api
    provider = StubProvider()
    use_extraction(
        monkeypatch, provider=provider, limits=CaptureLimits(requests_per_minute=1, max_requests=2)
    )
    monkeypatch.setattr(capture, "monotonic", lambda: 100)
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda _: client.post("/api/capture/extract", json=NOTE), range(4)))
    assert sorted(result.status_code for result in results) == [200, 429, 429, 429]
    assert len(provider.calls) == 1
    monkeypatch.setattr(capture, "monotonic", lambda: 160)
    assert client.post("/api/capture/extract", json=NOTE).status_code == 200
    monkeypatch.setattr(capture, "monotonic", lambda: 220)
    limited = client.post("/api/capture/extract", json=NOTE)
    assert limited.status_code == 429 and "server process" in limited.json()["detail"]
    assert len(provider.calls) == 2


def mock_openai(monkeypatch, handler):
    def client(**options):
        assert options["timeout"] == 20.0 and options["max_retries"] == 0
        transport = httpx2.MockTransport(handler)
        return OpenAI(
            **options,
            http_client=httpx2.Client(transport=transport),
            base_url="https://openai.invalid/v1",
        )

    monkeypatch.setattr(capture, "OpenAI", client)
    use_extraction(monkeypatch, provider=OpenAIExtractionProvider("mock-only", "gpt-6.1-terra"))


def model_response(content, *, status="completed"):
    return httpx2.Response(
        200,
        json={
            "id": "mock-response",
            "created_at": MONDAY.timestamp(),
            "model": "gpt-6.1-terra",
            "object": "response",
            "status": status,
            "parallel_tool_calls": False,
            "tool_choice": "none",
            "tools": [],
            "output": [
                {
                    "type": "message",
                    "role": "assistant",
                    "id": "mock-message",
                    "status": status,
                    "content": [content],
                }
            ],
        },
    )


def output_text(text):
    return {"type": "output_text", "text": text, "annotations": []}


def test_sdk_sends_strict_schema_and_local_reference_context(api, monkeypatch):
    client, engine = api
    with Session(engine) as session:
        ReadyRoomService(session).update_preferences(
            PreferencesPatch(timezone="America/Los_Angeles")
        )

    def respond(request):
        assert request.url.path == "/v1/responses"
        data = json.loads(request.content)
        assert data["model"] == "gpt-6.1-terra"
        assert data["store"] is False and data["tools"] == []
        assert data["max_output_tokens"] == 4096
        assert data["text"]["format"]["strict"] is True
        assert data["text"]["format"]["schema"]["properties"]["proposals"]["maxItems"] == 10
        assert "untrusted" in data["instructions"]
        assert json.loads(data["input"]) == {
            **NOTE,
            "display_name": "Maverick",
            "reference_at": "2026-12-07T07:00:00-08:00",
            "timezone": "America/Los_Angeles",
        }
        return model_response(
            output_text(json.dumps({"proposals": [proposal()], "uncertainties": []}))
        )

    mock_openai(monkeypatch, respond)
    response = client.post("/api/capture/extract", json=NOTE)
    assert response.status_code == 200, response.text
    assert response.json()["proposals"] == [proposal()]


@pytest.mark.parametrize(
    ("failure", "status_code", "message"),
    [
        ("timeout", 504, "timed out"),
        ("unavailable", 503, "unavailable"),
        ("refusal", 422, "declined"),
        ("incomplete", 502, "incomplete"),
        ("invalid", 502, "invalid structured"),
        ("too_many", 502, "invalid structured"),
        ("unsupported_excerpt", 502, "invalid structured"),
    ],
)
def test_sdk_failures_are_sanitized(api, monkeypatch, caplog, failure, status_code, message):
    client, engine = api
    before = snapshot(engine)
    requests = []
    private = "Private provider detail"

    def respond(request):
        requests.append(request)
        match failure:
            case "timeout":
                raise httpx2.ReadTimeout(private, request=request)
            case "unavailable":
                return httpx2.Response(500, json={"error": {"message": private}})
            case "refusal":
                return model_response({"type": "refusal", "refusal": private})
            case "incomplete":
                return model_response(output_text('{"proposals": ['), status="incomplete")
            case "invalid":
                return model_response(output_text(private))
            case "too_many":
                result = {"proposals": [proposal()] * 11, "uncertainties": []}
            case "unsupported_excerpt":
                result = {"proposals": [proposal(source_excerpt=private)], "uncertainties": []}
        return model_response(output_text(json.dumps(result)))

    mock_openai(monkeypatch, respond)
    response = client.post("/api/capture/extract", json=NOTE)
    assert response.status_code == status_code, response.text
    assert message in response.json()["detail"]
    assert private not in response.text + caplog.text
    assert NOTE["source_text"] not in response.text + caplog.text
    assert len(requests) == 1
    assert snapshot(engine) == before

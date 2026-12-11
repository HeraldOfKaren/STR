import json
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from os import getenv
from threading import Lock
from time import monotonic
from typing import Annotated, Protocol
from zoneinfo import ZoneInfo

from openai import APIResponseValidationError, APITimeoutError, OpenAI, OpenAIError
from openai.types.responses import Response
from pydantic import BaseModel, Field, ValidationError

from ..capture_contracts import CaptureSource, ExtractionRead, ExtractionResult
from .capture_prompt import CAPTURE_INSTRUCTIONS


class CaptureFailure(Enum):
    DISABLED = "AI-assisted capture is disabled."
    CONFIGURATION = "AI-assisted capture is missing required server configuration."
    RATE_LIMIT = "The AI capture request rate limit has been reached. Try again later."
    LIFETIME_LIMIT = "This server process has reached its AI capture request limit."
    TIMEOUT = "The AI capture provider timed out."
    UNAVAILABLE = "The AI capture provider is unavailable."
    REFUSAL = "The AI capture provider declined to extract commitments from this source."
    INCOMPLETE = "The AI capture provider returned an incomplete result."
    INVALID_OUTPUT = "The AI capture provider returned an invalid structured result."


class CaptureError(Exception):
    def __init__(self, failure: CaptureFailure) -> None:
        super().__init__(failure.value)
        self.failure = failure


@dataclass(frozen=True)
class ExtractionContext:
    reference_at: datetime
    timezone: str
    display_name: str


class ExtractionProvider(Protocol):
    def extract(self, source: CaptureSource, context: ExtractionContext) -> ExtractionResult: ...


class OpenAIExtractionProvider:
    def __init__(self, api_key: str, model: str) -> None:
        self._api_key = api_key
        self._model = model

    def extract(self, source: CaptureSource, context: ExtractionContext) -> ExtractionResult:
        reference_at = context.reference_at.astimezone(ZoneInfo(context.timezone))
        payload = {
            **source.model_dump(mode="json"),
            "reference_at": reference_at.isoformat(),
            "timezone": context.timezone,
            "display_name": context.display_name,
        }
        try:
            with OpenAI(
                api_key=self._api_key, timeout=20.0, max_retries=0, _strict_response_validation=True
            ) as client:
                response = client.responses.create(
                    model=self._model,
                    instructions=CAPTURE_INSTRUCTIONS,
                    input=json.dumps(payload),
                    tools=[],
                    store=False,
                    max_output_tokens=4096,
                    text={
                        "format": {
                            "type": "json_schema",
                            "name": "ready_room_extraction",
                            "strict": True,
                            "schema": ExtractionResult.model_json_schema(),
                        }
                    },
                )
        except APITimeoutError:
            raise CaptureError(CaptureFailure.TIMEOUT) from None
        except APIResponseValidationError:
            raise CaptureError(CaptureFailure.INVALID_OUTPUT) from None
        except OpenAIError:
            raise CaptureError(CaptureFailure.UNAVAILABLE) from None

        if not isinstance(response, Response):
            raise CaptureError(CaptureFailure.INVALID_OUTPUT)
        if any(
            item.type == "refusal"
            for output in response.output
            if output.type == "message"
            for item in output.content
        ):
            raise CaptureError(CaptureFailure.REFUSAL)
        if response.status == "failed":
            raise CaptureError(CaptureFailure.UNAVAILABLE)
        if response.status != "completed":
            raise CaptureError(CaptureFailure.INCOMPLETE)
        try:
            return ExtractionResult.model_validate_json(response.output_text, strict=True)
        except ValidationError:
            raise CaptureError(CaptureFailure.INVALID_OUTPUT) from None


class CaptureLimits(BaseModel):
    requests_per_minute: Annotated[int, Field(gt=0)] = 5
    max_requests: Annotated[int, Field(gt=0, le=100)] = 100


class ExtractionLimiter:
    def __init__(self, limits: CaptureLimits) -> None:
        self._limits = limits
        self._lock = Lock()
        self._requests: deque[float] = deque()
        self._total = 0

    def acquire(self) -> None:
        with self._lock:
            if self._total >= self._limits.max_requests:
                raise CaptureError(CaptureFailure.LIFETIME_LIMIT)
            now = monotonic()
            while self._requests and self._requests[0] <= now - 60:
                self._requests.popleft()
            if len(self._requests) >= self._limits.requests_per_minute:
                raise CaptureError(CaptureFailure.RATE_LIMIT)
            self._requests.append(now)
            self._total += 1


class CaptureExtraction:
    def __init__(
        self,
        *,
        enabled: bool,
        provider: ExtractionProvider | None = None,
        limits: CaptureLimits | None = None,
    ) -> None:
        self._enabled = enabled
        self._provider = provider
        self._limiter = ExtractionLimiter(limits or CaptureLimits())

    @classmethod
    def from_environment(cls) -> "CaptureExtraction":
        if getenv("AI_CAPTURE_ENABLED", "false").strip().lower() not in {"true", "1", "yes", "on"}:
            return cls(enabled=False)
        key = getenv("OPENAI_API_KEY", "").strip()
        model = getenv("OPENAI_MODEL", "gpt-6.1-terra").strip()
        if not key or not model:
            return cls(enabled=True)
        try:
            limits = CaptureLimits(
                requests_per_minute=getenv("AI_CAPTURE_REQUESTS_PER_MINUTE", "5"),
                max_requests=getenv("AI_CAPTURE_MAX_REQUESTS", "100"),
            )
        except ValidationError:
            return cls(enabled=True)
        return cls(enabled=True, provider=OpenAIExtractionProvider(key, model), limits=limits)

    @property
    def available(self) -> bool:
        return self._enabled and self._provider is not None

    def extract(self, source: CaptureSource, context: ExtractionContext) -> ExtractionRead:
        if not self._enabled:
            raise CaptureError(CaptureFailure.DISABLED)
        if self._provider is None:
            raise CaptureError(CaptureFailure.CONFIGURATION)
        self._limiter.acquire()
        result = self._provider.extract(source, context)
        if any(
            not proposal.source_excerpt.strip() or proposal.source_excerpt not in source.source_text
            for proposal in result.proposals
        ):
            raise CaptureError(CaptureFailure.INVALID_OUTPUT)
        return ExtractionRead(
            proposals=result.proposals,
            uncertainties=result.uncertainties,
            outcome="PROPOSALS_FOUND" if result.proposals else "NO_ACTIONABLE_COMMITMENTS",
        )

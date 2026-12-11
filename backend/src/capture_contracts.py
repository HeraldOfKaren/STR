from typing import Annotated, Literal, Self

from pydantic import Field, StringConstraints, model_validator

from .contracts import (
    CaptureCreate,
    CommitmentDraft,
    CommitmentFields,
    Input,
    Minutes,
    Timestamp,
    Title,
)
from .domain import CommitmentType, Importance, SourceType

MAX_PROPOSALS = 10


class CaptureSource(CaptureCreate):
    source_type: Literal[SourceType.NOTE, SourceType.EMAIL]
    source_text: Annotated[str, Field(max_length=8000)]


class CommitmentProposal(CommitmentFields):
    title: Title
    description: str | None
    commitment_type: CommitmentType
    start_at: Timestamp | None
    end_at: Timestamp | None
    due_at: Timestamp | None
    estimated_effort_minutes: Minutes
    importance: Importance
    source_excerpt: Annotated[str, StringConstraints(min_length=1, max_length=8000)]
    effort_is_estimated: bool
    uncertainties: list[str]

    @model_validator(mode="after")
    def validate_proposed_schedule(self) -> Self:
        if self.commitment_type == CommitmentType.FIXED:
            if self.due_at is not None:
                raise ValueError("Use end_at for fixed proposals")
            if self.start_at and self.end_at and self.end_at <= self.start_at:
                raise ValueError("A proposed fixed interval must be in chronological order")
        elif self.start_at is not None or self.end_at is not None:
            raise ValueError("Flexible proposals cannot have a fixed interval")
        return self


class ExtractionResult(Input):
    proposals: Annotated[list[CommitmentProposal], Field(max_length=MAX_PROPOSALS)]
    uncertainties: list[str]


class ExtractionRead(ExtractionResult):
    outcome: Literal["PROPOSALS_FOUND", "NO_ACTIONABLE_COMMITMENTS"]


class ReviewedCommitment(CommitmentDraft):
    source_excerpt: str | None = None
    effort_is_estimated: bool | None = None
    uncertainties: list[str] | None = None


class CaptureConfirmation(CaptureSource):
    proposals: Annotated[list[ReviewedCommitment], Field(min_length=1, max_length=MAX_PROPOSALS)]


class CaptureCapabilities(Input):
    available: bool

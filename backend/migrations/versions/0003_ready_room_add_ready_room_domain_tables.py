"""Add Ready Room domain tables

Revision ID: 0003_ready_room
Revises: 0002_demo_counter
Create Date: 2026-12-09 21:16:35.090869
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_ready_room"
down_revision: str | Sequence[str] | None = "0002_demo_counter"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "captures",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column(
            "source_type",
            sa.Enum(
                "MANUAL",
                "NOTE",
                "EMAIL",
                name="sourcetype",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("source_text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "preferences",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("display_name", sa.String(), nullable=False),
        sa.Column("timezone", sa.String(), nullable=False),
        sa.Column("workday_start", sa.Time(), nullable=False),
        sa.Column("workday_end", sa.Time(), nullable=False),
        sa.Column("working_days", sa.JSON(), nullable=False),
        sa.Column("capacity_reserve_percent", sa.Integer(), nullable=False),
        sa.Column("demo_initialized", sa.Boolean(), nullable=False),
        sa.CheckConstraint(
            "capacity_reserve_percent BETWEEN 0 AND 100", name="ck_preferences_reserve"
        ),
        sa.CheckConstraint("id = 1", name="ck_preferences_single_user"),
        sa.CheckConstraint("workday_start < workday_end", name="ck_preferences_workday"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "recurrences",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "commitment_type",
            sa.Enum(
                "FIXED",
                "FLEXIBLE",
                name="commitmenttype",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column(
            "importance",
            sa.Enum(
                "LOW",
                "NORMAL",
                "HIGH",
                name="importance",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("estimated_effort_minutes", sa.Integer(), nullable=True),
        sa.Column(
            "frequency",
            sa.Enum(
                "DAILY",
                "WEEKLY",
                "MONTHLY",
                "QUARTERLY",
                name="frequency",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("anchor_date", sa.Date(), nullable=False),
        sa.Column("local_time", sa.Time(), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "(commitment_type = 'FIXED' AND duration_minutes IS NOT NULL AND duration_minutes > 0 AND estimated_effort_minutes IS NULL) OR (commitment_type = 'FLEXIBLE' AND duration_minutes IS NULL AND estimated_effort_minutes IS NOT NULL AND estimated_effort_minutes > 0)",
            name="ck_recurrence_shape",
        ),
        sa.CheckConstraint("length(trim(title)) BETWEEN 1 AND 200", name="ck_recurrence_title"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "commitments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "commitment_type",
            sa.Enum(
                "FIXED",
                "FLEXIBLE",
                name="commitmenttype",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("start_at", sa.DateTime(), nullable=True),
        sa.Column("end_at", sa.DateTime(), nullable=True),
        sa.Column("due_at", sa.DateTime(), nullable=True),
        sa.Column("estimated_effort_minutes", sa.Integer(), nullable=True),
        sa.Column("percent_complete", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("progress_updated_at", sa.DateTime(), nullable=True),
        sa.Column(
            "importance",
            sa.Enum(
                "LOW",
                "NORMAL",
                "HIGH",
                name="importance",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum(
                "OPEN",
                "IN_PROGRESS",
                "COMPLETED",
                "CANCELLED",
                name="commitmentstatus",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("capture_id", sa.Integer(), nullable=True),
        sa.Column("recurrence_id", sa.Integer(), nullable=True),
        sa.Column("occurrence_date", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint(
            "(commitment_type = 'FIXED' AND start_at IS NOT NULL AND end_at IS NOT NULL AND end_at > start_at AND due_at IS NULL) OR (commitment_type = 'FLEXIBLE' AND start_at IS NULL AND end_at IS NULL AND estimated_effort_minutes IS NOT NULL)",
            name="ck_commitment_shape",
        ),
        sa.CheckConstraint(
            "(status = 'COMPLETED' AND percent_complete = 100 AND completed_at IS NOT NULL) OR (completed_at IS NULL AND ((status = 'OPEN' AND percent_complete = 0) OR (status = 'IN_PROGRESS' AND percent_complete BETWEEN 1 AND 99) OR (status = 'CANCELLED' AND percent_complete < 100)))",
            name="ck_commitment_status_progress",
        ),
        sa.CheckConstraint(
            "(recurrence_id IS NULL) = (occurrence_date IS NULL)",
            name="ck_commitment_occurrence_link",
        ),
        sa.CheckConstraint(
            "estimated_effort_minutes IS NULL OR estimated_effort_minutes > 0",
            name="ck_commitment_positive_effort",
        ),
        sa.CheckConstraint("length(trim(title)) BETWEEN 1 AND 200", name="ck_commitment_title"),
        sa.CheckConstraint("percent_complete BETWEEN 0 AND 100", name="ck_commitment_progress"),
        sa.ForeignKeyConstraint(
            ["capture_id"],
            ["captures.id"],
        ),
        sa.ForeignKeyConstraint(
            ["recurrence_id"],
            ["recurrences.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("recurrence_id", "occurrence_date", name="uq_commitment_occurrence"),
    )
    op.create_index(op.f("ix_commitments_capture_id"), "commitments", ["capture_id"], unique=False)
    op.create_index(op.f("ix_commitments_due_at"), "commitments", ["due_at"], unique=False)
    op.create_index(op.f("ix_commitments_start_at"), "commitments", ["start_at"], unique=False)
    op.create_index(
        "ix_commitments_status_type", "commitments", ["status", "commitment_type"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_commitments_status_type", table_name="commitments")
    op.drop_index(op.f("ix_commitments_start_at"), table_name="commitments")
    op.drop_index(op.f("ix_commitments_due_at"), table_name="commitments")
    op.drop_index(op.f("ix_commitments_capture_id"), table_name="commitments")
    op.drop_table("commitments")
    op.drop_table("recurrences")
    op.drop_table("preferences")
    op.drop_table("captures")

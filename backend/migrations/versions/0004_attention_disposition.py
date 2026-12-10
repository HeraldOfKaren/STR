"""Add the OBE disposition and track meaningful commitment updates."""

import sqlalchemy as sa
from alembic import op

revision = "0004_attention_disposition"
down_revision = "0003_ready_room"
branch_labels = None
depends_on = None

STATUS_PROGRESS = (
    "(status = 'COMPLETED' AND percent_complete = 100 AND completed_at IS NOT NULL) OR "
    "(completed_at IS NULL AND ((status = 'OPEN' AND percent_complete = 0) OR "
    "(status = 'IN_PROGRESS' AND percent_complete BETWEEN 1 AND 99) OR "
    "(status IN ({dispositions}) AND percent_complete < 100)))"
)


def upgrade() -> None:
    with op.batch_alter_table("commitments") as batch:
        batch.add_column(sa.Column("last_user_update_at", sa.DateTime(), nullable=True))
        batch.drop_constraint("commitmentstatus", type_="check")
        batch.drop_constraint("ck_commitment_status_progress", type_="check")
        batch.create_check_constraint(
            "commitmentstatus", "status IN ('OPEN', 'IN_PROGRESS', 'COMPLETED', 'CANCELLED', 'OBE')"
        )
        batch.create_check_constraint(
            "ck_commitment_status_progress",
            STATUS_PROGRESS.format(dispositions="'CANCELLED', 'OBE'"),
        )

    # Prior versions only changed updated_at on open commitments through user actions.
    op.execute(
        "UPDATE commitments SET last_user_update_at = updated_at "
        "WHERE status IN ('OPEN', 'IN_PROGRESS') AND updated_at > created_at"
    )


def downgrade() -> None:
    if op.get_bind().scalar(
        sa.text("SELECT EXISTS (SELECT 1 FROM commitments WHERE status = 'OBE')")
    ):
        raise RuntimeError(
            "Cannot downgrade while OBE commitments exist; 0003 cannot retain that disposition"
        )
    with op.batch_alter_table("commitments") as batch:
        batch.drop_constraint("commitmentstatus", type_="check")
        batch.drop_constraint("ck_commitment_status_progress", type_="check")
        batch.create_check_constraint(
            "commitmentstatus", "status IN ('OPEN', 'IN_PROGRESS', 'COMPLETED', 'CANCELLED')"
        )
        batch.create_check_constraint(
            "ck_commitment_status_progress", STATUS_PROGRESS.format(dispositions="'CANCELLED'")
        )
        batch.drop_column("last_user_update_at")

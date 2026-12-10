"""Create and seed the demo counter."""

import sqlalchemy as sa
from alembic import op


revision = "0002_demo_counter"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    counter = op.create_table(
        "demo_counter",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("value", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.CheckConstraint("value >= 0", name="ck_demo_counter_value_nonnegative"),
    )
    op.bulk_insert(counter, [{"id": 1, "value": 0}])


def downgrade() -> None:
    op.drop_table("demo_counter")

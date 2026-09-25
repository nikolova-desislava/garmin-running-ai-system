"""Add structured single-user training goals."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "1b7c2d9e4f60"
down_revision = "f9c5d31e264a"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "training_goals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("focus_key", sa.String(length=120), nullable=False),
        sa.Column("intent", sa.String(length=20), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column(
            "target",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=True,
        ),
        sa.Column("deadline", sa.Date(), nullable=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint("intent IN ('improve', 'maintain', 'prepare')", name="ck_training_goal_intent"),
        sa.CheckConstraint("status IN ('active', 'paused', 'archived')", name="ck_training_goal_status"),
        sa.CheckConstraint("priority > 0", name="ck_training_goal_priority"),
        sa.CheckConstraint("revision > 0", name="ck_training_goal_revision"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "uq_training_goal_active_priority",
        "training_goals",
        ["priority"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
        sqlite_where=sa.text("status = 'active'"),
    )


def downgrade() -> None:
    op.drop_index("uq_training_goal_active_priority", table_name="training_goals")
    op.drop_table("training_goals")

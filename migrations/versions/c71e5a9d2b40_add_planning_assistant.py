"""add durable planning assistant runs and proposals

Revision ID: c71e5a9d2b40
Revises: 7d91c3a4e6f2
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "c71e5a9d2b40"
down_revision = "7d91c3a4e6f2"
branch_labels = None
depends_on = None


JSON_VALUE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade():
    with op.batch_alter_table("calendar_workout_requests") as batch_op:
        batch_op.add_column(sa.Column("actual_distance_km", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("actual_duration_min", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("actual_difficulty", sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column("actual_interval_details", sa.Text(), nullable=True))
        batch_op.create_check_constraint(
            "ck_calendar_request_actual_distance",
            "actual_distance_km IS NULL OR actual_distance_km > 0",
        )
        batch_op.create_check_constraint(
            "ck_calendar_request_actual_duration",
            "actual_duration_min IS NULL OR actual_duration_min >= 0",
        )
        batch_op.create_check_constraint(
            "ck_calendar_request_actual_difficulty",
            "actual_difficulty IS NULL OR actual_difficulty IN ('easier', 'as_expected', 'harder')",
        )
    with op.batch_alter_table("session_outcomes") as batch_op:
        batch_op.add_column(sa.Column("actual_distance_km", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("actual_interval_details", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("difficulty", sa.String(length=20), nullable=True))
        batch_op.create_check_constraint(
            "ck_outcome_actual_distance",
            "actual_distance_km IS NULL OR actual_distance_km > 0",
        )
        batch_op.create_check_constraint(
            "ck_outcome_difficulty",
            "difficulty IS NULL OR difficulty IN ('easier', 'as_expected', 'harder')",
        )
    op.create_table(
        "assistant_threads",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("selected_week", sa.Date(), nullable=False),
        sa.Column("selected_session_id", sa.Uuid(), nullable=True),
        sa.Column("messages", JSON_VALUE, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint("status IN ('active', 'closed')", name="ck_assistant_thread_status"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "assistant_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("thread_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("request", sa.Text(), nullable=False),
        sa.Column("prompt_version", sa.String(length=80), nullable=False),
        sa.Column("model", sa.String(length=120), nullable=True),
        sa.Column("state", JSON_VALUE, nullable=False),
        sa.Column("trace", JSON_VALUE, nullable=False),
        sa.Column("usage", JSON_VALUE, nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint(
            "status IN ('running', 'completed', 'failed', 'cancelled', 'awaiting_approval')",
            name="ck_assistant_run_status",
        ),
        sa.ForeignKeyConstraint(["thread_id"], ["assistant_threads.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_assistant_runs_thread_id"), "assistant_runs", ["thread_id"])
    op.create_table(
        "assistant_proposals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("thread_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("source_version_id", sa.Uuid(), nullable=False),
        sa.Column("source_session_id", sa.Uuid(), nullable=True),
        sa.Column("source_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("candidate_id", sa.String(length=64), nullable=False),
        sa.Column("payload", JSON_VALUE, nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("evidence_refs", JSON_VALUE, nullable=False),
        sa.Column("accepted_version_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint(
            "kind IN ('exercise_substitution', 'session_adjustment', 'week_schedule')",
            name="ck_assistant_proposal_kind",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'accepted', 'rejected', 'expired')",
            name="ck_assistant_proposal_status",
        ),
        sa.ForeignKeyConstraint(["accepted_version_id"], ["plan_versions.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["run_id"], ["assistant_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_session_id"], ["planned_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_version_id"], ["plan_versions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["thread_id"], ["assistant_threads.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_assistant_proposals_run_id"), "assistant_proposals", ["run_id"])
    op.create_index(op.f("ix_assistant_proposals_thread_id"), "assistant_proposals", ["thread_id"])


def downgrade():
    op.drop_index(op.f("ix_assistant_proposals_thread_id"), table_name="assistant_proposals")
    op.drop_index(op.f("ix_assistant_proposals_run_id"), table_name="assistant_proposals")
    op.drop_table("assistant_proposals")
    op.drop_index(op.f("ix_assistant_runs_thread_id"), table_name="assistant_runs")
    op.drop_table("assistant_runs")
    op.drop_table("assistant_threads")
    with op.batch_alter_table("session_outcomes") as batch_op:
        batch_op.drop_constraint("ck_outcome_difficulty", type_="check")
        batch_op.drop_constraint("ck_outcome_actual_distance", type_="check")
        batch_op.drop_column("difficulty")
        batch_op.drop_column("actual_interval_details")
        batch_op.drop_column("actual_distance_km")
    with op.batch_alter_table("calendar_workout_requests") as batch_op:
        batch_op.drop_constraint("ck_calendar_request_actual_difficulty", type_="check")
        batch_op.drop_constraint("ck_calendar_request_actual_duration", type_="check")
        batch_op.drop_constraint("ck_calendar_request_actual_distance", type_="check")
        batch_op.drop_column("actual_interval_details")
        batch_op.drop_column("actual_difficulty")
        batch_op.drop_column("actual_duration_min")
        batch_op.drop_column("actual_distance_km")

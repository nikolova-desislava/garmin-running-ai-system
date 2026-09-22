"""Add weekly training targets independently of generated plans.

Revision ID: b8e61f24c093
Revises: a72d4e9b031f
"""

from alembic import op
import sqlalchemy as sa


revision = "b8e61f24c093"
down_revision = "a72d4e9b031f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "weekly_training_targets",
        sa.Column("week_start", sa.Date(), primary_key=True),
        sa.Column("run_days", sa.Integer(), nullable=True),
        sa.Column("strength_days", sa.Integer(), nullable=True),
        sa.Column("dance_days", sa.Integer(), nullable=True),
        sa.Column("recovery_days", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("run_days IS NULL OR run_days BETWEEN 0 AND 7", name="ck_weekly_target_runs"),
        sa.CheckConstraint("strength_days IS NULL OR strength_days BETWEEN 0 AND 7", name="ck_weekly_target_strength"),
        sa.CheckConstraint("dance_days IS NULL OR dance_days BETWEEN 0 AND 7", name="ck_weekly_target_dance"),
        sa.CheckConstraint("recovery_days IS NULL OR recovery_days BETWEEN 0 AND 7", name="ck_weekly_target_recovery"),
        sa.CheckConstraint("run_days + recovery_days <= 7", name="ck_weekly_runs_recovery"),
        sa.CheckConstraint("strength_days + recovery_days <= 7", name="ck_weekly_strength_recovery"),
        sa.CheckConstraint("dance_days + recovery_days <= 7", name="ck_weekly_dance_recovery"),
    )


def downgrade() -> None:
    op.drop_table("weekly_training_targets")

"""Add dated workout requests independently of generated plans.

Revision ID: c4f91a7e2d60
Revises: b8e61f24c093
"""

from alembic import op
import sqlalchemy as sa


revision = "c4f91a7e2d60"
down_revision = "b8e61f24c093"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_context().dialect.name == "sqlite":
        monday = "strftime('%w', week_start) = '1'"
        in_week = "request_date BETWEEN week_start AND date(week_start, '+6 days')"
    else:
        monday = "EXTRACT(ISODOW FROM week_start) = 1"
        in_week = "request_date BETWEEN week_start AND week_start + 6"
    op.create_table(
        "calendar_workout_requests",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("request_date", sa.Date(), nullable=False),
        sa.Column("activity_type", sa.String(20), nullable=False),
        sa.Column("subtype", sa.String(30), nullable=True),
        sa.Column("distance_km", sa.Float(), nullable=True),
        sa.Column("duration_min", sa.Float(), nullable=True),
        sa.Column("intensity", sa.String(20), nullable=True),
        sa.Column("description", sa.String(200), nullable=True),
        sa.CheckConstraint(
            "activity_type IN ('run', 'strength', 'dance', 'other')",
            name="ck_calendar_request_activity",
        ),
        sa.CheckConstraint(
            "subtype IS NULL OR "
            "(activity_type = 'run' AND subtype IN ('easy', 'long', 'intervals', 'tempo')) OR "
            "(activity_type = 'strength' AND subtype IN ('upper_body', 'lower_body', 'hyrox', 'full_body'))",
            name="ck_calendar_request_subtype",
        ),
        sa.CheckConstraint(
            "intensity IS NULL OR intensity IN ('very_easy', 'easy', 'moderate', 'hard', 'variable')",
            name="ck_calendar_request_intensity",
        ),
        # IEEE double maximum bounds reject infinity and PostgreSQL NaN.
        # The input contract also rejects NaN before SQLite can coerce it to NULL.
        sa.CheckConstraint(
            "distance_km IS NULL OR "
            "(activity_type = 'run' AND distance_km > 0 AND distance_km <= 1.7976931348623157e308)",
            name="ck_calendar_request_distance",
        ),
        sa.CheckConstraint(
            "duration_min IS NULL OR "
            "(activity_type IN ('strength', 'dance', 'other') "
            "AND duration_min > 0 AND duration_min <= 1.7976931348623157e308)",
            name="ck_calendar_request_duration",
        ),
        sa.CheckConstraint(
            "(activity_type = 'other' AND description IS NOT NULL "
            "AND length(trim(description)) BETWEEN 1 AND 200) OR "
            "(activity_type <> 'other' AND description IS NULL)",
            name="ck_calendar_request_description",
        ),
        sa.CheckConstraint(monday, name="ck_calendar_request_monday"),
        sa.CheckConstraint(in_week, name="ck_calendar_request_week"),
    )
    op.create_index("ix_calendar_requests_week_date", "calendar_workout_requests", ["week_start", "request_date"])


def downgrade() -> None:
    op.drop_index("ix_calendar_requests_week_date", table_name="calendar_workout_requests")
    op.drop_table("calendar_workout_requests")

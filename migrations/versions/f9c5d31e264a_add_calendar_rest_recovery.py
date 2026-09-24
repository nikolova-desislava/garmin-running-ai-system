"""Allow Rest/Recovery entries in the existing calendar table."""

from alembic import op
import sqlalchemy as sa

revision = "f9c5d31e264a"
down_revision = "e8b4c20d153f"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("calendar_workout_requests") as batch:
        batch.drop_constraint("ck_calendar_request_activity", type_="check")
        batch.create_check_constraint("ck_calendar_request_activity",
            "activity_type IN ('run', 'strength', 'dance', 'other', 'recovery')")
        batch.create_check_constraint("ck_calendar_request_recovery",
            "activity_type <> 'recovery' OR intensity IS NULL")


def downgrade():
    if not op.get_context().as_sql and op.get_bind().scalar(sa.text(
        "SELECT COUNT(*) FROM calendar_workout_requests WHERE activity_type = 'recovery'"
    )):
        raise ValueError("Cannot downgrade while Rest/Recovery calendar entries exist")
    with op.batch_alter_table("calendar_workout_requests") as batch:
        batch.drop_constraint("ck_calendar_request_recovery", type_="check")
        batch.drop_constraint("ck_calendar_request_activity", type_="check")
        batch.create_check_constraint("ck_calendar_request_activity",
            "activity_type IN ('run', 'strength', 'dance', 'other')")

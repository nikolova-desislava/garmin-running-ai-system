"""Allow recording a completed calendar request without generating a plan."""

from alembic import op
import sqlalchemy as sa

revision = "e8b4c20d153f"
down_revision = "d7a3b19f042e"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("calendar_workout_requests", sa.Column("completed_on", sa.Date(), nullable=True))


def downgrade():
    if not op.get_context().as_sql and op.get_bind().scalar(sa.text(
        "SELECT COUNT(*) FROM calendar_workout_requests WHERE completed_on IS NOT NULL"
    )):
        raise ValueError("Cannot downgrade while request completion records exist")
    op.drop_column("calendar_workout_requests", "completed_on")

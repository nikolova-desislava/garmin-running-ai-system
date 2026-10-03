"""Link recurring templates to dated requests, preserving one-off exceptions."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "4fa81c6d205b"
down_revision = "3e9f721ac604"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "recurring_calendar_occurrences",
        sa.Column("template_id", sa.Uuid(), nullable=False),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=True),
        sa.Column("template", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=False),
        sa.Column("overridden", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.PrimaryKeyConstraint("template_id", "week_start"),
        sa.UniqueConstraint("request_id"),
        sa.ForeignKeyConstraint(["request_id"], ["calendar_workout_requests.id"], ondelete="SET NULL"),
    )


def downgrade():
    if not op.get_context().as_sql and op.get_bind().execute(
        sa.text("SELECT COUNT(*) FROM recurring_calendar_occurrences")
    ).scalar():
        raise ValueError("Recurring occurrence history exists; export/remove it explicitly before downgrading.")
    op.drop_table("recurring_calendar_occurrences")

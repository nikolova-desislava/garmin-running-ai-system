"""Retain typed workout details and input identities on immutable prescriptions."""

from alembic import op
import sqlalchemy as sa

revision = "d7a3b19f042e"
down_revision = "c4f91a7e2d60"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("planned_sessions") as batch:
        batch.add_column(sa.Column("calendar_request_id", sa.Uuid(), nullable=True))
        batch.add_column(sa.Column("workout", sa.JSON(), nullable=True))
        batch.alter_column("planned_duration_min", existing_type=sa.Integer(), type_=sa.Float(), existing_nullable=True)


def downgrade():
    if not op.get_context().as_sql and op.get_bind().scalar(sa.text(
        "SELECT COUNT(*) FROM planned_sessions WHERE planned_duration_min != CAST(planned_duration_min AS INTEGER)"
    )):
        raise ValueError("Cannot downgrade: fractional workout durations would be lost")
    with op.batch_alter_table("planned_sessions") as batch:
        batch.drop_column("workout")
        batch.drop_column("calendar_request_id")
        batch.alter_column("planned_duration_min", existing_type=sa.Float(), type_=sa.Integer(),
                           existing_nullable=True, postgresql_using="planned_duration_min::integer")

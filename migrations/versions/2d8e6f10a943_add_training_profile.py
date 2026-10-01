"""Add a revision-checked single-user training profile; no record backfill."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "2d8e6f10a943"
down_revision = "1b7c2d9e4f60"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "training_profile",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("content", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint("id = 1", name="ck_training_profile_singleton"),
        sa.CheckConstraint("revision > 0", name="ck_training_profile_revision"),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade():
    # Refuse silent loss of personal setup data on a populated database.
    bind = op.get_bind()
    if not op.get_context().as_sql and bind.execute(sa.text("SELECT COUNT(*) FROM training_profile")).scalar():
        raise ValueError("Training profile contains data; export/remove it explicitly before downgrading.")
    op.drop_table("training_profile")

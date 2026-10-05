"""Persist immutable rolling outlook revisions."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "7d91c3a4e6f2"
down_revision = "4fa81c6d205b"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "training_outlook_revisions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("outlook_id", sa.Uuid(), nullable=False),
        sa.Column("revision_number", sa.Integer(), nullable=False),
        sa.Column("parent_revision_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("factual_cutoff", sa.Date(), nullable=False),
        sa.Column("input_fingerprint", sa.String(length=64), nullable=False),
        sa.Column(
            "content",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("revision_number > 0", name="ck_training_outlook_revision_positive"),
        sa.CheckConstraint("start_date <= end_date", name="ck_training_outlook_date_order"),
        sa.CheckConstraint(
            "status IN ('current', 'superseded')",
            name="ck_training_outlook_status",
        ),
        sa.ForeignKeyConstraint(
            ["parent_revision_id"], ["training_outlook_revisions.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("outlook_id", "revision_number", name="uq_training_outlook_revision"),
    )
    op.create_index(
        "ix_training_outlook_revisions_outlook_id",
        "training_outlook_revisions",
        ["outlook_id"],
    )
    op.create_index(
        "ix_training_outlook_revisions_start_date",
        "training_outlook_revisions",
        ["start_date"],
    )
    op.create_index(
        "uq_training_outlook_one_current",
        "training_outlook_revisions",
        ["status"],
        unique=True,
        postgresql_where=sa.text("status = 'current'"),
        sqlite_where=sa.text("status = 'current'"),
    )


def downgrade():
    if not op.get_context().as_sql:
        connection = op.get_bind()
        if connection.execute(sa.text(
            "SELECT COUNT(*) FROM training_outlook_revisions"
        )).scalar():
            raise ValueError(
                "Training outlook history exists; export/remove it explicitly before downgrading."
            )
    op.drop_index("uq_training_outlook_one_current", table_name="training_outlook_revisions")
    op.drop_index("ix_training_outlook_revisions_start_date", table_name="training_outlook_revisions")
    op.drop_index("ix_training_outlook_revisions_outlook_id", table_name="training_outlook_revisions")
    op.drop_table("training_outlook_revisions")

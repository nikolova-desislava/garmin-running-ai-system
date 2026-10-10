"""Add optional workout feelings independently of performance metrics.

Revision ID: a72d4e9b031f
Revises: 5cbdc6c292da
"""

from alembic import op
import sqlalchemy as sa


revision = "a72d4e9b031f"
down_revision = "5cbdc6c292da"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "session_outcomes",
        sa.Column(
            "feeling", sa.String(10),
            sa.CheckConstraint(
                "feeling IS NULL OR feeling IN ('strong', 'neutral', 'weak')",
                name="ck_outcome_feeling",
            ),
            nullable=True,
        ),
    )
    op.add_column("session_outcomes", sa.Column("weak_reasons", sa.JSON(), nullable=True))


def downgrade() -> None:
    # Later SQLite batch migrations reflect this column-level check as a table
    # constraint.  Drop it explicitly in batch mode so a full downgrade remains
    # portable after those migrations have rebuilt the table.
    with op.batch_alter_table("session_outcomes") as batch_op:
        batch_op.drop_constraint("ck_outcome_feeling", type_="check")
        batch_op.drop_column("weak_reasons")
        batch_op.drop_column("feeling")

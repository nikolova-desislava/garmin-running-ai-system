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
    op.drop_column("session_outcomes", "weak_reasons")
    op.drop_column("session_outcomes", "feeling")

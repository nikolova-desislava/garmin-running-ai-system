"""Store simple recovery declarations without converting historical ratings."""

from alembic import op
import sqlalchemy as sa

revision = "3e9f721ac604"
down_revision = "2d8e6f10a943"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("recovery_checkins", sa.Column("feeling", sa.String(10),
        sa.CheckConstraint("feeling IS NULL OR feeling IN ('great', 'neutral', 'low')",
                           name="ck_checkin_feeling"), nullable=True))
    op.add_column("recovery_checkins", sa.Column("reasons", sa.JSON(none_as_null=True), nullable=True))


def downgrade():
    populated = not op.get_context().as_sql and op.get_bind().execute(sa.text(
        "SELECT COUNT(*) FROM recovery_checkins WHERE feeling IS NOT NULL OR "
        "(reasons IS NOT NULL AND CAST(reasons AS TEXT) <> 'null')")).scalar()
    if populated:
        raise ValueError("Cannot downgrade: simple recovery answers would be lost. Export or migrate them first.")
    op.drop_column("recovery_checkins", "reasons")
    op.drop_column("recovery_checkins", "feeling")

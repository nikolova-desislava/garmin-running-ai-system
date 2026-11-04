"""Store uploaded activity history separately from plans."""
from alembic import op
import sqlalchemy as sa

revision = "ab619df02345"
down_revision = "c71e5a9d2b40"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("activity_imports",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("file_hash", sa.String(64), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_table("imported_activities",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("identity", sa.String(255), unique=True, nullable=False),
        sa.Column("import_id", sa.Uuid(), sa.ForeignKey("activity_imports.id"), nullable=False),
        sa.Column("activity_date", sa.Date(), nullable=False),
        sa.Column("sport", sa.String(100), nullable=False),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index("ix_imported_activities_activity_date", "imported_activities", ["activity_date"])


def downgrade():
    if not op.get_context().as_sql and op.get_bind().execute(
        sa.text("SELECT COUNT(*) FROM activity_imports")
    ).scalar():
        raise ValueError("Imported history exists. Back it up and remove it explicitly before downgrading.")
    op.drop_index("ix_imported_activities_activity_date", table_name="imported_activities")
    op.drop_table("imported_activities")
    op.drop_table("activity_imports")

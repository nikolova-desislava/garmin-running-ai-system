"""Cache detailed run measurements independently of activity summaries."""
from alembic import op
import sqlalchemy as sa
revision = 'be721ef03456'
down_revision = 'ab619df02345'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('run_details',
        sa.Column('activity_id',sa.Uuid(),sa.ForeignKey('imported_activities.id'),primary_key=True),
        sa.Column('fingerprint',sa.String(64),nullable=False),
        sa.Column('content',sa.JSON(),nullable=False),
        sa.Column('fetched_at',sa.DateTime(timezone=True),nullable=False))


def downgrade():
    op.drop_table('run_details')

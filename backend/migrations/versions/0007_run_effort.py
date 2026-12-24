"""how hard Claude thinks in each run

Revision ID: 0007
Revises: 0006
"""
import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Empty for the runs that are there already: they had the model's own default.
    op.add_column("agent_runs", sa.Column("effort", sa.String(16), nullable=True))


def downgrade() -> None:
    op.drop_column("agent_runs", "effort")

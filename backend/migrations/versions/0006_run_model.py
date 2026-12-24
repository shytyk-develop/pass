"""the Claude model of each run

Revision ID: 0006
Revises: 0005
"""
import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Empty for the runs that are there already: they used whatever Claude Code's default was.
    op.add_column("agent_runs", sa.Column("model", sa.String(16), nullable=True))


def downgrade() -> None:
    op.drop_column("agent_runs", "model")

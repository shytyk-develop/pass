"""setup of Claude for each site

Revision ID: 0004
Revises: 0003
"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sites", sa.Column("agent_pr_number", sa.Integer(), nullable=True))
    op.add_column(
        "sites", sa.Column("agent_confirmed_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("sites", "agent_confirmed_at")
    op.drop_column("sites", "agent_pr_number")

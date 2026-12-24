"""OpenAI and Gemini next to Claude

Revision ID: 0009
Revises: 0008
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Every run so far was Claude's.
    op.add_column(
        "agent_runs",
        sa.Column("provider", sa.String(16), nullable=False, server_default="claude"),
    )
    op.alter_column(
        "agent_runs", "model", type_=sa.String(64), existing_type=sa.String(16), existing_nullable=True
    )
    op.create_table(
        "site_keys",
        sa.Column("site_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("provider", sa.String(16), nullable=False),
        sa.Column("auth", sa.String(16), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("problem", sa.String(16), nullable=True),
        sa.ForeignKeyConstraint(["site_id"], ["sites.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("site_id", "provider"),
    )
    # The columns in `sites` stay as they are, with their data; nothing reads them any more. `auth` is
    # empty: whether Claude has a subscription or an API key is only in the repository's file so far.
    op.execute(
        """
        INSERT INTO site_keys (site_id, provider, confirmed_at, problem)
        SELECT id, 'claude', agent_confirmed_at, agent_problem FROM sites
        WHERE agent_confirmed_at IS NOT NULL OR agent_problem IS NOT NULL
        """
    )


def downgrade() -> None:
    op.execute(
        """
        UPDATE sites SET agent_confirmed_at = k.confirmed_at, agent_problem = k.problem
        FROM site_keys k WHERE k.site_id = sites.id AND k.provider = 'claude'
        """
    )
    op.drop_table("site_keys")
    # The names of the other providers' models are too long for the old column, and it had only Claude.
    op.execute("UPDATE agent_runs SET model = NULL WHERE provider <> 'claude'")
    op.alter_column(
        "agent_runs", "model", type_=sa.String(16), existing_type=sa.String(64), existing_nullable=True
    )
    op.drop_column("agent_runs", "provider")

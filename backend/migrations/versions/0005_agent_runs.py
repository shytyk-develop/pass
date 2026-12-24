"""runs of Claude in GitHub Actions

Revision ID: 0005
Revises: 0004
"""
import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "agent_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "request_id",
            sa.Uuid(),
            sa.ForeignKey("requests.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("base_sha", sa.String(64), nullable=True),
        sa.Column("commit_sha", sa.String(64), nullable=True),
        sa.Column("dispatched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("workflow_run_id", sa.BigInteger(), nullable=True),
        sa.Column("url", sa.String(1024), nullable=True),
        sa.Column("stop_requested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index(
        "ix_agent_runs_request_id_created_at", "agent_runs", ["request_id", "created_at"]
    )
    op.add_column("requests", sa.Column("draft_sha", sa.String(64), nullable=True))
    op.add_column("requests", sa.Column("watched_by", sa.Uuid(), nullable=True))
    op.add_column(
        "requests", sa.Column("watched_until", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("sites", sa.Column("agent_problem", sa.String(16), nullable=True))


def downgrade() -> None:
    op.drop_column("sites", "agent_problem")
    op.drop_column("requests", "watched_until")
    op.drop_column("requests", "watched_by")
    op.drop_column("requests", "draft_sha")
    op.drop_table("agent_runs")

"""going back to an earlier version

Revision ID: 0008
Revises: 0007
"""
import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("requests", sa.Column("merge_sha", sa.String(64), nullable=True))
    op.add_column("requests", sa.Column("merged_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("requests", sa.Column("deploy_url", sa.String(1024), nullable=True))
    op.add_column("requests", sa.Column("restore_sha", sa.String(64), nullable=True))
    op.add_column("requests", sa.Column("restore_base", sa.String(64), nullable=True))
    op.add_column(
        "agent_runs",
        sa.Column("updates_draft", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    # merge_sha stays empty here: Pass asks GitHub for it when it first needs one (app/versions.py).
    op.execute(
        """
        UPDATE requests SET merged_at = e.ts
        FROM (SELECT request_id, min(ts) AS ts FROM events
              WHERE text LIKE 'Merged PR%' GROUP BY request_id) e
        WHERE e.request_id = requests.id
        """
    )
    op.execute(
        "UPDATE requests SET merged_at = created_at WHERE status = 'live' AND merged_at IS NULL"
    )
    op.execute(
        """
        UPDATE requests SET deploy_url = left(e.url, 1024)
        FROM (SELECT DISTINCT ON (request_id) request_id,
                     substring(text FROM '^Production is live · (https?://.+)$') AS url
              FROM events WHERE text LIKE 'Production is live · http%'
              ORDER BY request_id, ts DESC) e
        WHERE e.request_id = requests.id AND requests.status = 'live'
        """
    )


def downgrade() -> None:
    op.drop_column("agent_runs", "updates_draft")
    for column in ("restore_base", "restore_sha", "deploy_url", "merged_at", "merge_sha"):
        op.drop_column("requests", column)

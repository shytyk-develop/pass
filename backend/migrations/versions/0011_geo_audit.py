"""A full GEO audit: who the customers of a site are, and what the job on GitHub needs to survive a restart

Revision ID: 0011
Revises: 0010
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

REPORT = (
    ("effort", sa.String(16)),
    ("run_url", sa.String(1024)),
    ("dispatched_at", sa.DateTime(timezone=True)),
    ("stop_requested_at", sa.DateTime(timezone=True)),
    ("watched_by", postgresql.UUID(as_uuid=True)),
    ("watched_until", sa.DateTime(timezone=True)),
)
SITE = (("country", sa.String(2)), ("language", sa.String(2)), ("market", sa.String(300)))


def upgrade() -> None:
    for name, kind in SITE:
        op.add_column("sites", sa.Column(name, kind, nullable=True))
    for name, kind in REPORT:
        op.add_column("geo_reports", sa.Column(name, kind, nullable=True))


def downgrade() -> None:
    # The code before this knows nothing of audits, and would never finish one that is going on.
    op.execute("DELETE FROM geo_reports WHERE kind = 'audit'")
    for name, _ in reversed(REPORT):
        op.drop_column("geo_reports", name)
    for name, _ in reversed(SITE):
        op.drop_column("sites", name)

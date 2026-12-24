"""sites, and the site of each request

Requests from before this migration keep an empty site_id.

Revision ID: 0003
Revises: 0002
"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sites",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("repo", sa.String(255), nullable=False),
        sa.Column("github_repo_id", sa.BigInteger(), nullable=False),
        sa.Column("installation_id", sa.BigInteger(), nullable=False),
        sa.Column("default_branch", sa.String(255), nullable=False),
        sa.Column("production_url", sa.String(1024), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("user_id", "github_repo_id"),
    )
    op.add_column("requests", sa.Column("site_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "requests_site_id_fkey", "requests", "sites", ["site_id"], ["id"], ondelete="SET NULL"
    )
    op.create_index("ix_requests_site_id_created_at", "requests", ["site_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_requests_site_id_created_at", "requests")
    op.drop_constraint("requests_site_id_fkey", "requests")
    op.drop_column("requests", "site_id")
    op.drop_table("sites")

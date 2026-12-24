"""requests and events, as create_all used to make them

Databases from before Alembic already have both tables. `if_not_exists` leaves those tables and
their rows alone, so the same command works for an existing and for an empty database.

Revision ID: 0001
Revises:
"""
import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "requests",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("status", sa.String(9), nullable=False),
        sa.Column("branch", sa.String(255), nullable=True),
        sa.Column("preview_url", sa.String(1024), nullable=True),
        sa.Column("pr_number", sa.Integer(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        if_not_exists=True,
    )
    op.create_table(
        "events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "request_id",
            sa.Uuid(),
            sa.ForeignKey("requests.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("ts", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("source", sa.String(64), nullable=False),
        sa.Column("level", sa.String(16), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        if_not_exists=True,
    )
    op.create_index("ix_events_request_id_ts", "events", ["request_id", "ts"], if_not_exists=True)


def downgrade() -> None:
    # Nothing on purpose: the tables may be older than this migration and hold real data.
    pass

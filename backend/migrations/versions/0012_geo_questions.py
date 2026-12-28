"""The questions that the customers of a site would ask, kept with the site

Revision ID: 0012
Revises: 0011
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sites", sa.Column("geo_questions", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    # The code before this knows nothing of answers, nor of the two steps that ask Google. The audits themselves stay.
    op.execute("DELETE FROM geo_reports WHERE kind = 'answers'")
    op.execute(
        """UPDATE geo_reports SET data = jsonb_set(data, '{steps}', (
             SELECT coalesce(jsonb_agg(step ORDER BY place), '[]'::jsonb)
             FROM jsonb_array_elements(data->'steps') WITH ORDINALITY AS steps(step, place)
             WHERE step->>'id' NOT IN ('questions', 'google')))
           WHERE kind = 'audit' AND data ? 'steps'"""
    )
    op.execute("DELETE FROM site_keys WHERE provider = 'olostep'")
    op.drop_column("sites", "geo_questions")

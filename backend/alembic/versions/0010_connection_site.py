"""connection site (Jira cloudId, URL and name)

Revision ID: 0010
Revises: 0009
"""

import sqlalchemy as sa

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The status column is a plain varchar, so the new "needs_site" status needs no change.
    op.add_column("connections", sa.Column("site_id", sa.String(64), nullable=True))
    op.add_column("connections", sa.Column("site_url", sa.String(512), nullable=True))
    op.add_column("connections", sa.Column("site_name", sa.String(255), nullable=True))


def downgrade() -> None:
    op.drop_column("connections", "site_name")
    op.drop_column("connections", "site_url")
    op.drop_column("connections", "site_id")

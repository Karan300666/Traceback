"""conversation titles and assistant message metadata

Revision ID: 0009
Revises: 0008
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("conversations", sa.Column("title", sa.String(80), nullable=True))
    op.add_column("messages", sa.Column("metadata", JSONB(), nullable=True))

    # Same rule as app.services.conversations.make_title: collapse whitespace, trim,
    # keep at most 80 characters. Conversations without a user message stay untitled.
    op.execute(
        """
        UPDATE conversations AS c
        SET title = NULLIF(rtrim(left(btrim(regexp_replace(m.content, '\\s+', ' ', 'g')), 80)), '')
        FROM (
            SELECT DISTINCT ON (conversation_id) conversation_id, content
            FROM messages
            WHERE role = 'user'
            ORDER BY conversation_id, created_at, id
        ) AS m
        WHERE m.conversation_id = c.id AND c.title IS NULL
        """
    )


def downgrade() -> None:
    op.drop_column("messages", "metadata")
    op.drop_column("conversations", "title")

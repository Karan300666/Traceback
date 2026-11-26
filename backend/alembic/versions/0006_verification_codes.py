"""verification codes

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("email_verification_tokens", sa.Column("code_hash", sa.String(64), nullable=True))
    op.add_column(
        "email_verification_tokens",
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("email_verification_tokens", "attempts")
    op.drop_column("email_verification_tokens", "code_hash")
"""drop unused unsubscribed_at (unsubscribe now hard-deletes)

Revision ID: 0004_drop_unsubscribed_at
Revises: 0003_confirmation_sent_at
Create Date: 2026-08-01
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0004_drop_unsubscribed_at"
down_revision: Union[str, None] = "0003_confirmation_sent_at"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_column("subscribers", "unsubscribed_at")


def downgrade() -> None:
    op.add_column(
        "subscribers",
        sa.Column("unsubscribed_at", sa.DateTime(timezone=True), nullable=True),
    )

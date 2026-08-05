"""track confirmation_sent_at for resend cooldown

Revision ID: 0003_confirmation_sent_at
Revises: 0002_error_events
Create Date: 2026-07-31
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003_confirmation_sent_at"
down_revision: Union[str, None] = "0002_error_events"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "subscribers",
        sa.Column("confirmation_sent_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("subscribers", "confirmation_sent_at")

"""youtube_account

The YouTube account downloads sign in with when a video is age-restricted (see
app/services/youtube_account.py).

Revision ID: f3c8d5e1a9b7
Revises: e2b7c4d9a6f1
Create Date: 2026-12-07 12:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f3c8d5e1a9b7"
down_revision: Union[str, None] = "e2b7c4d9a6f1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "youtube_account",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("cookies", sa.Text(), nullable=False),
        sa.Column("linked_at", sa.DateTime(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("checked_at", sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("youtube_account")

"""song_lyrics_heard

What a song's lyrics check heard in the vocals and decided (see
app/services/lyrics_heard.py), the check's version, and the md5 of the lyrics
it checked.

Revision ID: e2b7c4d9a6f1
Revises: d7a3f2c9e1b4
Create Date: 2026-12-06 21:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e2b7c4d9a6f1"
down_revision: Union[str, None] = "d7a3f2c9e1b4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("songs", sa.Column("lyrics_heard", sa.Text(), nullable=True))
    op.add_column(
        "songs", sa.Column("lyrics_heard_version", sa.Integer(), nullable=True)
    )
    op.add_column(
        "songs", sa.Column("lyrics_heard_lrc_md5", sa.String(length=32), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("songs", "lyrics_heard_lrc_md5")
    op.drop_column("songs", "lyrics_heard_version")
    op.drop_column("songs", "lyrics_heard")

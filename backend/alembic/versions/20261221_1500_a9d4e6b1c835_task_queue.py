"""task_queue

The background job queue: a row per task, and one per running worker lane (see
app/jobs/task_queue.py).

A batch run still waiting in the old queue is marked interrupted, so the
worker queues it again when it starts.

Revision ID: a9d4e6b1c835
Revises: f3c8d5e1a9b7
Create Date: 2026-12-21 15:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a9d4e6b1c835"
down_revision: Union[str, None] = "f3c8d5e1a9b7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "tasks",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("args", sa.JSON(), nullable=False),
        sa.Column("kwargs", sa.JSON(), nullable=False),
        sa.Column("queue", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("run_at", sa.DateTime(), nullable=False),
        sa.Column("retries", sa.Integer(), nullable=False),
        sa.Column("crashes", sa.Integer(), nullable=False),
        sa.Column("cancel_requested", sa.Boolean(), nullable=False),
        sa.Column("dedupe_key", sa.String(), nullable=True),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_tasks_waiting", "tasks", ["status", "queue", "run_at"])
    op.create_index("ix_tasks_dedupe_key", "tasks", ["dedupe_key"])
    op.create_table(
        "worker_lanes",
        sa.Column("name", sa.String(), primary_key=True),
        sa.Column("seen_at", sa.DateTime(), nullable=False),
    )
    op.execute("UPDATE batch_runs SET status = 'interrupted' WHERE status = 'queued'")


def downgrade() -> None:
    op.drop_table("worker_lanes")
    op.drop_index("ix_tasks_dedupe_key", table_name="tasks")
    op.drop_index("ix_tasks_waiting", table_name="tasks")
    op.drop_table("tasks")

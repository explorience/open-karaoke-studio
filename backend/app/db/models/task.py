"""
The job queue: one row per background task, and one per running worker lane.
"""

from datetime import datetime
from typing import Any, Optional

from sqlalchemy import JSON, Boolean, DateTime, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.utils.clock import utc_now

from .base import Base


class QueuedTask(Base):
    """One background task, from being queued to its result.

    `app.jobs.task_queue` is the only code that writes these. A task is
    "queued" until a worker lane claims it, "running" while it works, then
    "done", "failed" or "cancelled". One that asks to be tried again goes back
    to "queued" with a later `run_at`. Finished rows are deleted after a week.
    """

    __tablename__ = "tasks"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    # Which function: a name registered with @task_queue.task.
    name: Mapped[str] = mapped_column(String, nullable=False)
    args: Mapped[Any] = mapped_column(JSON, nullable=False, default=list)
    kwargs: Mapped[Any] = mapped_column(JSON, nullable=False, default=dict)
    queue: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False, default="queued")
    # Not started before this; waiting tasks run in this order.
    run_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utc_now)
    # Times the task asked to be tried again (a full GPU, a network blip).
    retries: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Times the process died while running it.
    crashes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Set to stop a running task; the supervisor kills its process.
    cancel_requested: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    # What the task is for, when only one should be on its way at a time.
    dedupe_key: Mapped[Optional[str]] = mapped_column(String, nullable=True, index=True)
    result: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utc_now
    )
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    __table_args__ = (Index("ix_tasks_waiting", "status", "queue", "run_at"),)


class WorkerLane(Base):
    """A worker lane that is up, as the supervisor last saw it."""

    __tablename__ = "worker_lanes"

    name: Mapped[str] = mapped_column(String, primary_key=True)
    seen_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

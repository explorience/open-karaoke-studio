"""The background job queue, kept in the `tasks` table.

Anything can queue a task by name (`task_queue.send_task`); the worker
(app/jobs/worker.py) runs it. The worker has three lanes, each a process of
its own (app/jobs/lane.py), so what a song needs before it can be sung never
waits behind anything else. Within a lane, an earlier queue is emptied before
a later one is looked at.

This module only touches the database, so the API can import it without
loading the task functions and the audio models they use.
"""

import json
import logging
import threading
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Callable, Iterable, Iterator, NoReturn, Optional, Union

from sqlalchemy import case

from app.utils.clock import utc_now

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Lane:
    """One worker process: the queues it serves, in order, and how many tasks
    it runs at once."""

    name: str
    queues: tuple[str, ...]
    slots: int = 1


LANES = (
    # Download and separation, one at a time on the GPU. The backfill queue is
    # library-wide re-downloads.
    Lane("audio", ("audio", "audio_backfill")),
    # Alignment and transcription, one at a time on the GPU. The backfill queue
    # is library-wide runs and checks nobody is waiting for.
    Lane("lyrics", ("lyrics", "lyrics_backfill")),
    # Everything that can finish after the song is playable, and the batch
    # runs. Mostly network and CPU work, so a few at once.
    Lane("enrichment", ("enrichment",), slots=3),
)

DEFAULT_QUEUE = "enrichment"
# The queue a task goes on unless its sender names one.
TASK_QUEUES = {
    "process_youtube_job": "audio",
    "process_audio_job": "audio",
    "upgrade_song_audio_source": "audio_backfill",
    "align_song_lyrics": "lyrics",
    "align_lyrics_words": "lyrics",
    # One someone asked for; "Redo all" sends its songs to lyrics_backfill.
    "redo_song_lyrics": "lyrics",
    "check_song_lyrics_shift": "lyrics_backfill",
    "check_song_lyrics_heard": "lyrics_backfill",
    # Runs in the process that aligned lyrics, after the song it's on.
    "release_gpu_memory": "lyrics",
}

LIVE_STATUSES = ("queued", "running")

# How long a finished task's row is kept, to look back at.
KEEP_FINISHED = timedelta(days=7)
# A lane not seen for this long isn't running.
LANE_SEEN_WITHIN = timedelta(seconds=20)


def new_task_id() -> str:
    return str(uuid.uuid4())


def lane_for(queue: str) -> Lane:
    return next(lane for lane in LANES if queue in lane.queues)


class Retry(Exception):
    """Raised by a task to be run again after `countdown` seconds."""

    def __init__(self, countdown: float = 0, exc: Optional[BaseException] = None):
        super().__init__(f"Retry in {countdown}s: {exc!r}")
        self.countdown = countdown


@dataclass(frozen=True)
class Request:
    """The queued task a function is running as. No id when called directly."""

    id: Optional[str] = None
    retries: int = 0
    crashes: int = 0


_NO_REQUEST = Request()
_running = threading.local()


def current_request() -> Request:
    return getattr(_running, "request", _NO_REQUEST)


@contextmanager
def _running_as(request: Request) -> Iterator[None]:
    before = current_request()
    _running.request = request
    try:
        yield
    finally:
        _running.request = before


class Task:
    """A function that can be queued. Calling it runs it here and now."""

    def __init__(self, function: Callable, name: str, bind: bool, max_retries: int):
        self.function = function
        self.name = name
        self.bind = bind
        self.max_retries = max_retries
        self.__name__ = function.__name__
        self.__doc__ = function.__doc__

    @property
    def request(self) -> Request:
        return current_request()

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        return self.run_as(_NO_REQUEST, *args, **kwargs)

    def run_as(self, request: Request, *args: Any, **kwargs: Any) -> Any:
        """Run as the queued task `request` describes."""
        with _running_as(request):
            if self.bind:
                return self.function(self, *args, **kwargs)
            return self.function(*args, **kwargs)

    def retry(
        self, *, countdown: float, exc: Optional[BaseException] = None
    ) -> NoReturn:
        """Leave the task and have it run again after `countdown` seconds.

        Raises `exc` instead once the task has used up its retries.
        """
        if self.request.retries >= self.max_retries:
            raise exc or RuntimeError(
                f"{self.name} still not done after {self.max_retries} retries"
            )
        raise Retry(countdown, exc)


@dataclass(frozen=True)
class ClaimedTask:
    """A task a lane took off the queue and is running."""

    id: str
    name: str
    args: list = field(default_factory=list)
    kwargs: dict = field(default_factory=dict)
    retries: int = 0
    crashes: int = 0

    @property
    def request(self) -> Request:
        return Request(self.id, self.retries, self.crashes)


@dataclass(frozen=True)
class TaskOutcome:
    """Where a queued task has got to."""

    status: str
    result: Any = None
    error: Optional[str] = None

    @property
    def finished(self) -> bool:
        return self.status not in LIVE_STATUSES


class TaskQueue:
    def __init__(self) -> None:
        # Filled as the task modules are imported; the API's stays part empty.
        self.tasks: dict[str, Task] = {}
        # A lane's slots claim one at a time, so two of them can't each take a
        # crashed task (see claim). Only one process claims from a lane.
        self._claiming = threading.Lock()

    # --- Defining and queuing tasks ---

    def task(
        self, *, name: str, bind: bool = False, max_retries: int = 0
    ) -> Callable[[Callable], Task]:
        """Make a function a task. With `bind` it gets the Task as its first
        argument, for its request and retry."""

        def register(function: Callable) -> Task:
            task = Task(function, name, bind, max_retries)
            self.tasks[name] = task
            return task

        return register

    def send_task(
        self,
        name: str,
        args: Iterable[Any] = (),
        kwargs: Optional[dict] = None,
        *,
        queue: Optional[str] = None,
        task_id: Optional[str] = None,
        dedupe_key: Optional[str] = None,
    ) -> str:
        """Queue a task and return its id. Arguments must be plain JSON."""
        from app.db.database import get_db_session
        from app.db.models import QueuedTask

        now = utc_now()
        row = QueuedTask(
            id=task_id or new_task_id(),
            name=name,
            args=list(args),
            kwargs=kwargs or {},
            queue=queue or TASK_QUEUES.get(name, DEFAULT_QUEUE),
            status="queued",
            run_at=now,
            created_at=now,
            dedupe_key=dedupe_key,
        )
        sent_id = str(row.id)
        with get_db_session() as session:
            session.add(row)
            session.commit()
        return sent_id

    def cancel(
        self, task_ids: Union[str, Iterable[str]], *, running: bool = False
    ) -> int:
        """Take tasks off the queue; returns how many hadn't started.

        One that has started carries on, unless `running` asks for it to be
        stopped: the supervisor then kills the process running it. Only for a
        lane that runs one task at a time, since the others would die with it.
        """
        from app.db.database import get_db_session
        from app.db.models import QueuedTask

        ids = [task_ids] if isinstance(task_ids, str) else list(task_ids)
        if not ids:
            return 0
        with get_db_session() as session:
            named = session.query(QueuedTask).filter(QueuedTask.id.in_(ids))
            cancelled = named.filter(QueuedTask.status == "queued").update(
                {"status": "cancelled", "finished_at": utc_now()},
                synchronize_session=False,
            )
            if running:
                stoppable = [
                    q for lane in LANES if lane.slots == 1 for q in lane.queues
                ]
                named.filter(
                    QueuedTask.status == "running", QueuedTask.queue.in_(stoppable)
                ).update({"cancel_requested": True}, synchronize_session=False)
            session.commit()
        return cancelled

    # --- Looking at the queue ---

    def outcome(self, task_id: str) -> Optional[TaskOutcome]:
        """Where a task has got to; None when there's no such task."""
        from app.db.database import get_db_session
        from app.db.models import QueuedTask

        with get_db_session() as session:
            row = session.get(QueuedTask, task_id)
            if row is None:
                return None
            return TaskOutcome(row.status, row.result, row.error)

    def is_on_its_way(self, dedupe_key: str) -> bool:
        """Whether a task sent with this key is queued or running."""
        from app.db.database import get_db_session
        from app.db.models import QueuedTask

        with get_db_session() as session:
            return session.query(
                session.query(QueuedTask)
                .filter(
                    QueuedTask.dedupe_key == dedupe_key,
                    QueuedTask.status.in_(LIVE_STATUSES),
                )
                .exists()
            ).scalar()

    def has_waiting(self, queue: str) -> bool:
        """Whether a task on this queue is ready to start. One waiting out the
        time before a retry isn't."""
        from app.db.database import get_db_session
        from app.db.models import QueuedTask

        with get_db_session() as session:
            return session.query(
                session.query(QueuedTask)
                .filter(
                    QueuedTask.queue == queue,
                    QueuedTask.status == "queued",
                    QueuedTask.run_at <= utc_now(),
                )
                .exists()
            ).scalar()

    # --- For the worker ---

    def claim(self, queues: tuple[str, ...]) -> Optional[ClaimedTask]:
        """Take the next task off these queues, or None when nothing is ready.

        The row stays locked until it's marked running, and other claims skip
        locked rows, so no two take the same task.

        Tasks that were running when their process died go one at a time. The
        ones that were only running beside the culprit then finish, instead of
        going down with it again.

        Nothing is claimed while a running task is waiting to be stopped: the
        supervisor is about to kill this process.
        """
        from app.db.database import get_db_session
        from app.db.models import QueuedTask

        now = utc_now()
        with self._claiming, get_db_session() as session:
            running = (
                session.query(QueuedTask.cancel_requested, QueuedTask.crashes)
                .filter(QueuedTask.status == "running", QueuedTask.queue.in_(queues))
                .all()
            )
            if any(cancel_requested for cancel_requested, _ in running):
                return None
            ready = session.query(QueuedTask).filter(
                QueuedTask.status == "queued",
                QueuedTask.queue.in_(queues),
                QueuedTask.run_at <= now,
            )
            if any(crashes for _, crashes in running):
                ready = ready.filter(QueuedTask.crashes == 0)
            row = (
                ready.order_by(
                    case(
                        {queue: i for i, queue in enumerate(queues)},
                        value=QueuedTask.queue,
                    ),
                    QueuedTask.run_at,
                    QueuedTask.created_at,
                )
                .limit(1)
                .with_for_update(skip_locked=True)
                .first()
            )
            if row is None:
                return None
            row.status = "running"
            row.started_at = now
            claimed = ClaimedTask(
                row.id, row.name, row.args, row.kwargs, row.retries, row.crashes
            )
            session.commit()
            return claimed

    def finish(
        self, task_id: str, *, result: Any = None, error: Optional[str] = None
    ) -> None:
        """Record how a running task ended."""
        # Kept as JSON, and as its text where it isn't. What PostgreSQL refuses
        # (NaN, a NUL or half a character) is dropped: the worker saves this
        # until it succeeds.
        plain = json.loads(
            json.dumps(result, default=str), parse_constant=lambda _: None
        )
        if error:
            error = error.replace("\x00", "").encode("utf-8", "replace").decode()
        self._leave_running(
            task_id,
            status="failed" if error else "done",
            result=plain,
            error=error,
            finished_at=utc_now(),
        )

    def requeue(self, task_id: str, *, countdown: float, retries: int) -> None:
        """Put a running task back, to start again after `countdown` seconds."""
        self._leave_running(
            task_id,
            status="queued",
            run_at=utc_now() + timedelta(seconds=countdown),
            retries=retries,
        )

    @staticmethod
    def _leave_running(task_id: str, **values: Any) -> None:
        """Save how a running task ended.

        One someone asked to stop stays as it is, even if it got to its end:
        the supervisor settles it once it has killed the process. So the kill
        always hits the task it was meant for, and a retry can't bring a
        cancelled task back.
        """
        from app.db.database import get_db_session
        from app.db.models import QueuedTask

        with get_db_session() as session:
            session.query(QueuedTask).filter(
                QueuedTask.id == task_id,
                QueuedTask.status == "running",
                QueuedTask.cancel_requested.is_(False),
            ).update({**values}, synchronize_session=False)
            session.commit()

    def lanes_to_stop(self) -> set[str]:
        """The lanes running a task someone asked to stop."""
        from app.db.database import get_db_session
        from app.db.models import QueuedTask

        with get_db_session() as session:
            rows = (
                session.query(QueuedTask.queue)
                .filter(
                    QueuedTask.status == "running",
                    QueuedTask.cancel_requested.is_(True),
                )
                .all()
            )
        return {lane_for(queue).name for (queue,) in rows}

    def delete_old(self) -> int:
        """Delete tasks that finished a while ago; returns how many."""
        from app.db.database import get_db_session
        from app.db.models import QueuedTask

        with get_db_session() as session:
            deleted = (
                session.query(QueuedTask)
                .filter(
                    QueuedTask.status.not_in(LIVE_STATUSES),
                    QueuedTask.finished_at < utc_now() - KEEP_FINISHED,
                )
                .delete(synchronize_session=False)
            )
            session.commit()
        return deleted

    # --- Which lanes are up ---

    def report_lanes(self, names: Iterable[str]) -> None:
        """Record that these lanes are up, and only these."""
        from app.db.database import get_db_session
        from app.db.models import WorkerLane

        up = list(names)
        now = utc_now()
        with get_db_session() as session:
            session.query(WorkerLane).filter(WorkerLane.name.not_in(up)).delete(
                synchronize_session=False
            )
            for name in up:
                session.merge(WorkerLane(name=name, seen_at=now))
            session.commit()

    def lanes_up(self) -> list[Lane]:
        from app.db.database import get_db_session
        from app.db.models import WorkerLane

        with get_db_session() as session:
            names = {
                name
                for (name,) in session.query(WorkerLane.name).filter(
                    WorkerLane.seen_at > utc_now() - LANE_SEEN_WITHIN
                )
            }
        return [lane for lane in LANES if lane.name in names]


task_queue = TaskQueue()

"""
Settle what a worker lane was doing when its process stopped.

A lane's process can end mid-task: a native segfault in CUDA code takes it
down with no Python exception, a deploy runs out of patience, or the
supervisor kills it to cancel a job. The task's row still says "running", and
so does the job people see. When the lane starts again nothing it was running
can still be running, so it's settled here first.

A task whose process died is tried once more, since a crash often doesn't
repeat. If it does, the task and its job fail, so one song can't keep taking
the lane down.
"""

import logging
from datetime import timedelta
from typing import Any, Iterable, Optional

from sqlalchemy.orm import Session

from app.db.models import DbJob, JobStatus, JobStep, QueuedTask
from app.jobs.stems import delete_unfinished_reprocess, has_finished_stems
from app.jobs.task_queue import LIVE_STATUSES
from app.repositories.job_repository import JobRepository
from app.repositories.song_repository import SongRepository
from app.utils.clock import utc_now

logger = logging.getLogger(__name__)

# Which job steps run on which queue; mirrors TASK_QUEUES in jobs/task_queue.
# None is a main pipeline job from before jobs carried a step.
QUEUE_STEPS: dict[str, set[Optional[JobStep]]] = {
    "audio": {JobStep.DOWNLOAD, JobStep.SEPARATE, None},
    "lyrics": {JobStep.ALIGN},
    "lyrics_backfill": {JobStep.ALIGN},
}

STARTED_STATUSES = {JobStatus.DOWNLOADING, JobStatus.PROCESSING}
INTERRUPTED_ERROR = "The worker stopped while running this job."
INTERRUPTED_SONG_MESSAGE = "Processing was interrupted (the worker restarted)."
CANCELLED_ERROR = "Cancelled by user"
CANCELLED_SONG_MESSAGE = "Processing was cancelled."
TRYING_AGAIN_MESSAGE = "Interrupted, starting again"

# How many times a task is started again after its process died.
MAX_CRASH_RETRIES = 1
# A job row is written just before its task is queued, so one this new may
# simply not have its task yet.
JOB_WITHOUT_TASK_AFTER = timedelta(minutes=1)


def recover_tasks(queues: Iterable[str]) -> int:
    """Settle the tasks these queues' lane was running. Returns how many.

    Cancelled ones end; a batch run's fails, because the run itself is resumed
    with a new task (jobs/_batch_runs); the rest go back on the queue, or fail
    if they've taken the process down before.
    """
    from app.db.database import get_db_session

    now = utc_now()
    with get_db_session() as session:
        tasks = (
            session.query(QueuedTask)
            .filter(QueuedTask.status == "running", QueuedTask.queue.in_(list(queues)))
            .all()
        )
        for task in tasks:
            job: Any = session.query(DbJob).filter(DbJob.task_id == task.id).first()
            if task.cancel_requested:
                task.status = "cancelled"
                task.finished_at = now
                if job is not None:
                    settle_cancelled_job(session, job)
                    if job.song_id:
                        delete_unfinished_reprocess(job.song_id)
            elif "run_id" in task.kwargs or task.crashes >= MAX_CRASH_RETRIES:
                task.status = "failed"
                task.error = INTERRUPTED_ERROR
                task.finished_at = now
                task.crashes += 1
            else:
                task.status = "queued"
                task.run_at = now
                task.crashes += 1
                if job is not None:
                    job.status = JobStatus.PENDING.value
                    job.status_message = TRYING_AGAIN_MESSAGE
            logger.warning(
                "%s[%s] was running when its worker stopped; now %s",
                task.name,
                task.id,
                task.status,
            )
        session.commit()
    return len(tasks)


def settle_cancelled_job(session: Session, job: Any) -> None:
    """Mark a job cancelled, and its song too if that leaves it unfinished.

    A cancelled alignment only loses the word timings. A finished song that was
    being separated again still has its old stems, and stays playable. The
    caller commits.
    """
    job.status = JobStatus.CANCELLED.value
    job.error = CANCELLED_ERROR
    job.completed_at = utc_now()
    if not job.song_id or job.step == JobStep.ALIGN.value:
        return
    songs = SongRepository(session)
    song = songs.fetch(job.song_id)
    if song is None:
        return
    if has_finished_stems(song):
        songs.update(job.song_id, status="processed", error_message=None)
    else:
        songs.update(job.song_id, status="error", error_message=CANCELLED_SONG_MESSAGE)


def _has_a_task(job, live_tasks: list[QueuedTask]) -> bool:
    return any(task.id == job.task_id or job.id in task.args for task in live_tasks)


def fail_interrupted_jobs(queues: Iterable[str]) -> int:
    """Fail unfinished jobs on `queues` that no task is going to finish.
    Returns how many.

    A failed download or separation leaves the song unplayable, so the song is
    marked as errored too. A failed alignment only loses the word timings: the
    song plays with the lyrics it already has, the same as any failed alignment.
    """
    steps: set[Optional[JobStep]] = set()
    for queue in queues:
        steps |= QUEUE_STEPS.get(queue, set())
    if not steps:
        return 0

    from app.db.database import get_db_session

    with get_db_session() as session:
        live_tasks = (
            session.query(QueuedTask).filter(QueuedTask.status.in_(LIVE_STATUSES)).all()
        )

    repo = JobRepository()
    now = utc_now()
    failed = 0
    for job in repo.get_in_flight_jobs():
        if job.step not in steps or _has_a_task(job, live_tasks):
            continue
        if job.status not in STARTED_STATUSES:
            created = job.created_at
            if created is None or created > now - JOB_WITHOUT_TASK_AFTER:
                continue
        job.status = JobStatus.FAILED
        job.error = INTERRUPTED_ERROR
        job.completed_at = now
        repo.update(job)
        if job.song_id and job.step != JobStep.ALIGN:
            with get_db_session() as session:
                SongRepository(session).update(
                    job.song_id,
                    status="error",
                    error_message=INTERRUPTED_SONG_MESSAGE,
                )
        failed += 1
    if failed:
        logger.warning("Failed %d jobs interrupted by a worker restart.", failed)
    return failed

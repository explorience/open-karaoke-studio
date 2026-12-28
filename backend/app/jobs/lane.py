"""One worker lane: a process that runs the tasks on its queues.

Started by the supervisor (app/jobs/worker.py), never by hand. Each slot is a
thread that takes the next task, runs it and takes another. The supervisor
talks to it over stdin: "stop" means finish what's running and exit; the pipe
closing means the supervisor itself is gone, and the process ends at once,
since nothing could manage it any more.
"""

import faulthandler
import importlib
import logging
import multiprocessing
import os
import signal
import sys
import threading
import time
from typing import Any, Callable

from .task_queue import LANES, ClaimedTask, Lane, Retry, task_queue

logger = logging.getLogger(__name__)

# Every module that defines tasks.
TASK_MODULES = (
    "audio_tasks",
    "audio_source_tasks",
    "lyrics_tasks",
    "lyrics_line_tasks",
    "lrc_offset_tasks",
    "lyrics_heard_tasks",
    "lyrics_redo_tasks",
    "batch_tasks",
    "metadata_tasks",
    "lyrics_dispatch",
)

# How long an idle slot waits before looking at the queue again.
POLL_SECONDS = 0.5
# Waits between tries when the database can't be reached.
DATABASE_RETRY_SECONDS = 5.0

_stopping = threading.Event()


def worker_stopping() -> bool:
    """Whether this process has been told to finish up and exit."""
    return _stopping.is_set()


def load_tasks() -> None:
    for module in TASK_MODULES:
        importlib.import_module(f"app.jobs.{module}")


def run_task(claimed: ClaimedTask) -> None:
    """Run one claimed task and record how it ended. Never raises."""
    started = time.monotonic()
    label = f"{claimed.name}[{claimed.id}]"
    logger.info("%s started", label)
    task = task_queue.tasks.get(claimed.name)
    try:
        if task is None:
            raise LookupError(f"No task called {claimed.name}")
        result = task.run_as(claimed.request, *claimed.args, **claimed.kwargs)
    except Retry as retry:
        logger.info("%s will be tried again in %ss", label, retry.countdown)
        countdown = retry.countdown
        _until_saved(
            lambda: task_queue.requeue(
                claimed.id, countdown=countdown, retries=claimed.retries + 1
            )
        )
    except BaseException as exc:  # pylint: disable=broad-exception-caught
        logger.error("%s failed", label, exc_info=True)
        error = f"{type(exc).__name__}: {exc}"
        _until_saved(lambda: task_queue.finish(claimed.id, error=error))
    else:
        logger.info("%s done in %.1fs", label, time.monotonic() - started)
        _until_saved(lambda: task_queue.finish(claimed.id, result=result))


def _until_saved(save: Callable[[], Any]) -> None:
    """A task whose end isn't recorded reads as running, and would be run
    again after a restart, so keep trying while the database is away."""
    while True:
        try:
            save()
            return
        except Exception:
            logger.error("Couldn't record how a task ended", exc_info=True)
            if _stopping.wait(DATABASE_RETRY_SECONDS):
                # Asked to stop: one last try, then leave it to the next start.
                try:
                    save()
                except Exception:
                    logger.error("Gave up recording how a task ended")
                return


def _serve(lane: Lane) -> None:
    while not _stopping.is_set():
        try:
            claimed = task_queue.claim(lane.queues)
        except Exception:
            logger.error("Couldn't read the task queue", exc_info=True)
            _stopping.wait(DATABASE_RETRY_SECONDS)
            continue
        if claimed is None:
            _stopping.wait(POLL_SECONDS)
        else:
            run_task(claimed)


def _listen_to_supervisor() -> None:
    for line in sys.stdin:
        if line.strip() == "stop":
            _stopping.set()
    # The supervisor is gone. Take ffmpeg and the like down too.
    if hasattr(os, "killpg"):
        os.killpg(os.getpgrp(), signal.SIGKILL)
    os._exit(1)


def recover(lane: Lane) -> None:
    """Settle what this lane was doing when its last process stopped."""
    from app.jobs._batch_runs import resume_interrupted_runs
    from app.utils.cleanup_jobs import fail_interrupted_jobs, recover_tasks

    recover_tasks(lane.queues)
    for step in (fail_interrupted_jobs, resume_interrupted_runs):
        try:
            step(lane.queues)
        except Exception:
            logger.error("Couldn't settle interrupted work", exc_info=True)


def main(name: str) -> None:
    from app.config import get_config
    from app.config.logging import send_worker_logs_to_worker_file, setup_logging

    # A crash in native code prints where each thread was.
    faulthandler.enable()
    # CUDA can't be used in a forked child.
    multiprocessing.set_start_method("spawn", force=True)
    setup_logging(get_config())
    send_worker_logs_to_worker_file()

    threading.Thread(target=_listen_to_supervisor, daemon=True).start()
    lane = next(lane for lane in LANES if lane.name == name)
    load_tasks()
    recover(lane)
    logger.info("Worker lane %s ready", name)

    slots = [
        threading.Thread(target=_serve, args=(lane,), name=f"{name}-{i}")
        for i in range(lane.slots)
    ]
    for slot in slots:
        slot.start()
    for slot in slots:
        slot.join()
    logger.info("Worker lane %s stopped", name)
    logging.shutdown()
    # Not a normal exit: threads the audio libraries leave behind can hang it.
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    # Run as a module this file is "__main__"; the tasks import it by name, so
    # hand over to that copy or worker_stopping would never see the stop.
    from app.jobs import lane as this_module

    this_module.main(sys.argv[1])

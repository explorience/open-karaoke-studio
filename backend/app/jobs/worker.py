"""The background worker: `python -m app.jobs.worker`.

A small supervisor that runs one process per lane (app/jobs/lane.py) and keeps
them going:

- a lane whose process dies is started again, and picks up what it was doing;
- a running task someone cancelled is stopped by killing its lane's process,
  which also frees the GPU memory it held;
- on Ctrl-C or SIGTERM every lane finishes the task it's on and exits. Batch
  runs stop between songs and resume on the next start, so the wait is one
  song. A second Ctrl-C kills the lanes outright.

With `--reload` (development) a change to the backend's code restarts each
lane once it's done with its current task.

It loads no audio or GPU code itself, so nothing a task does can take it down.
"""

import argparse
import logging
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Optional

from .task_queue import LANES, Lane, task_queue

if TYPE_CHECKING:
    from sqlalchemy import Connection

logger = logging.getLogger(__name__)

TICK_SECONDS = 0.5
# Between a lane dying and its next start, so one that can't start doesn't spin.
RESTART_DELAY_SECONDS = 5.0
REPORT_EVERY_SECONDS = 5.0
DELETE_OLD_EVERY_SECONDS = 60 * 60.0
# Any fixed number: the PostgreSQL lock that keeps a second worker out.
ONE_WORKER_LOCK = 5_123_519_300


class LaneProcess:
    """A lane's process: starting it, stopping it, noticing it died."""

    def __init__(self, lane: Lane, command: Optional[list[str]] = None):
        self.lane = lane
        self.command = command or [sys.executable, "-m", "app.jobs.lane", lane.name]
        self.process: Optional[subprocess.Popen] = None
        self.start_at = 0.0
        self._expected_to_exit = False

    @property
    def is_up(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def start(self) -> None:
        self._expected_to_exit = False
        self.process = subprocess.Popen(
            self.command,
            stdin=subprocess.PIPE,
            text=True,
            # A process group of its own: killing it takes the ffmpeg it
            # started along, and Ctrl-C reaches only the supervisor.
            start_new_session=True,
        )

    def stop(self) -> None:
        """Have it finish the task it's on and exit."""
        self._expected_to_exit = True
        if self.process is not None and self.process.stdin is not None:
            try:
                self.process.stdin.write("stop\n")
                self.process.stdin.flush()
            except (BrokenPipeError, ValueError):
                pass  # Already gone.

    def kill(self) -> None:
        self._expected_to_exit = True
        if self.process is None or self.process.poll() is not None:
            return
        if hasattr(os, "killpg"):
            os.killpg(self.process.pid, signal.SIGKILL)
        else:
            self.process.kill()
        self.process.wait()

    def settle(self) -> None:
        """Record what became of the tasks it was running when it was killed."""
        from app.utils.cleanup_jobs import recover_tasks

        recover_tasks(self.lane.queues)

    def keep_up(self) -> None:
        """Start it if it isn't running: at once if it was meant to exit, after
        a short wait if it died."""
        if self.is_up:
            return
        if self.process is not None:
            if not self._expected_to_exit:
                logger.error(
                    "Worker lane %s died (exit code %s); starting it again in %.0fs",
                    self.lane.name,
                    self.process.returncode,
                    RESTART_DELAY_SECONDS,
                )
                self.start_at = time.monotonic() + RESTART_DELAY_SECONDS
            if self.process.stdin is not None:
                self.process.stdin.close()
            self.process = None
        if time.monotonic() >= self.start_at:
            self.start()


class Supervisor:
    def __init__(self, only_worker: Optional["OnlyWorker"] = None) -> None:
        self.only_worker = only_worker
        self.lanes = [LaneProcess(lane) for lane in LANES]
        self.stopping = threading.Event()
        self._kill_now = threading.Event()
        self._reload = threading.Event()
        self._next_report = 0.0
        self._next_delete = 0.0

    def run(self) -> None:
        signal.signal(signal.SIGTERM, self._on_signal)
        signal.signal(signal.SIGINT, self._on_signal)
        while not self.stopping.is_set():
            self.tick()
            self.stopping.wait(TICK_SECONDS)
        for lane in self.lanes:
            lane.stop()
        # A task can still be cancelled while it's being waited for.
        while any(lane.is_up for lane in self.lanes):
            if self._kill_now.is_set():
                for lane in self.lanes:
                    lane.kill()
                break
            self._stop_cancelled()
            time.sleep(TICK_SECONDS)
        self._try("clear the worker's status", lambda: task_queue.report_lanes([]))
        logger.info("Worker stopped")

    def tick(self) -> None:
        if self._reload.is_set():
            self._reload.clear()
            logger.info("Code changed; restarting each lane after its current task")
            for lane in self.lanes:
                lane.stop()
        for lane in self.lanes:
            lane.keep_up()
        self._stop_cancelled()

        now = time.monotonic()
        if now >= self._next_report:
            self._next_report = now + REPORT_EVERY_SECONDS
            self._try("check this is the only worker", self._check_only_worker)
            up = [lane.lane.name for lane in self.lanes if lane.is_up]
            self._try("report the lanes", lambda: task_queue.report_lanes(up))
        if now >= self._next_delete:
            self._next_delete = now + DELETE_OLD_EVERY_SECONDS
            self._try("delete old tasks", task_queue.delete_old)

    def _check_only_worker(self) -> None:
        if self.only_worker is None or self.only_worker.still_is():
            return
        logger.error(
            "Another worker took over this database while the connection was "
            "down; stopping this one now"
        )
        self._kill_now.set()
        self.stopping.set()

    def _stop_cancelled(self) -> None:
        to_stop = self._try("look for cancelled tasks", task_queue.lanes_to_stop)
        for lane in self.lanes:
            if to_stop and lane.lane.name in to_stop:
                logger.info("Killing lane %s to cancel its task", lane.lane.name)
                lane.kill()
                # Settled here, not left to the lane's next start: that takes a
                # while, and until then the task would still read as running.
                self._try("settle a cancelled task", lane.settle)

    @staticmethod
    def _try(what: str, action):
        """The lanes keep working while the database is briefly away."""
        try:
            return action()
        except Exception:
            logger.error("Couldn't %s", what, exc_info=True)
            return None

    def _on_signal(self, *_args) -> None:
        if self.stopping.is_set():
            print("Killing the worker lanes now.", flush=True)
            self._kill_now.set()
            return
        print(
            "Stopping the worker once its current tasks finish "
            "(Ctrl-C again to kill them now)...",
            flush=True,
        )
        self.stopping.set()

    def reload_on_change(self) -> None:
        from watchfiles import PythonFilter, watch

        app_dir = Path(__file__).resolve().parents[1]
        for _ in watch(
            app_dir,
            watch_filter=PythonFilter(),
            stop_event=self.stopping,
            raise_interrupt=False,
        ):
            self._reload.set()


class OnlyWorker:
    """Keeps a second worker off this database, by holding a PostgreSQL lock.

    A second one would take the first one's running tasks for interrupted. The
    lock belongs to one connection and goes with it, when PostgreSQL restarts
    for example, so the supervisor keeps checking it still has it.
    """

    def __init__(self) -> None:
        self._connection: Optional["Connection"] = None

    def wait(self) -> None:
        """Take the lock, waiting for any other worker to let go of it."""
        told = False
        while not self._take():
            if not told:
                logger.warning("Another worker is using this database; waiting for it")
                told = True
            time.sleep(2)

    def still_is(self) -> bool:
        """Whether no other worker has the lock, taking it back if it was lost.
        Raises while the database can't be reached."""
        from sqlalchemy import text

        if self._connection is not None:
            try:
                self._connection.execute(text("SELECT 1"))
                return True
            except Exception:
                logger.warning("Lost the worker's lock; taking it again")
                self.release()
        return self._take()

    def release(self) -> None:
        if self._connection is not None:
            # Really closed: back in the pool it would keep the lock.
            self._connection.invalidate()
            self._connection.close()
            self._connection = None

    def _take(self) -> bool:
        from sqlalchemy import text

        from app.db.database import engine

        if engine.dialect.name != "postgresql":
            return True
        connection = engine.connect().execution_options(isolation_level="AUTOCOMMIT")
        try:
            taken = connection.execute(
                text("SELECT pg_try_advisory_lock(:key)"), {"key": ONE_WORKER_LOCK}
            ).scalar()
        except Exception:
            connection.close()
            raise
        if taken:
            self._connection = connection
        else:
            connection.close()
        return bool(taken)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the background worker.")
    parser.add_argument(
        "--reload", action="store_true", help="restart the lanes when code changes"
    )
    options = parser.parse_args()

    from app.config import get_config
    from app.config.logging import send_worker_logs_to_worker_file, setup_logging

    setup_logging(get_config())
    send_worker_logs_to_worker_file()

    only_worker = OnlyWorker()
    only_worker.wait()
    supervisor = Supervisor(only_worker)
    if options.reload:
        threading.Thread(target=supervisor.reload_on_change, daemon=True).start()
    try:
        supervisor.run()
    finally:
        only_worker.release()


if __name__ == "__main__":
    main()

"""A real worker lane whose tasks sleep, crash and so on. test_worker.py runs
it as a process: python lane_with_test_tasks.py <lane>."""

import ctypes
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[2]))

from app.jobs import lane  # noqa: E402
from app.jobs.task_queue import task_queue  # noqa: E402


@task_queue.task(name="note")
def note(path, text):
    with open(path, "a", encoding="utf-8") as f:
        f.write(f"{text}\n")


@task_queue.task(name="sleep")
def sleep(path, seconds):
    note(path, "started")
    # Like a separation: a child process of its own (ffmpeg), and time passing.
    child = subprocess.Popen(["sleep", "60"])
    note(path, f"child {child.pid}")
    time.sleep(seconds)
    child.kill()
    note(path, "finished")


@task_queue.task(name="segfault", bind=True)
def segfault(self, path, times):
    note(path, f"crashes {self.request.crashes}")
    if self.request.crashes < times:
        ctypes.string_at(0)
    return "survived"


lane.TASK_MODULES = ()
lane.main(sys.argv[1])

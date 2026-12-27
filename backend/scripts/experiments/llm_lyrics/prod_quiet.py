"""Stay out of prod's way: the benchmark shares its GPU."""

import re
import subprocess
import time
from typing import Callable

WORKER = "open-karaoke-studio-celery-1"
WORK = re.compile(r"Task \w+\[[\w-]+\] received|lign|eparat|ranscrib|celery\.redirected")


def is_busy(seconds: int = 45) -> bool:
    log = subprocess.run(
        ["docker", "logs", "--since", f"{seconds}s", WORKER], capture_output=True, text=True, check=True
    )
    return bool(WORK.search(log.stdout + log.stderr))


def wait(unload: Callable[[], None] = lambda: None) -> bool:
    """Wait until prod has been quiet for a while; True when it had to wait."""
    if not is_busy():
        return False
    unload()
    print("prod is busy, waiting", flush=True)
    while is_busy(90):
        time.sleep(15)
    print("prod is quiet", flush=True)
    return True

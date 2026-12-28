"""The project's .env is read wherever app.config is, not only by the API."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

CONFIG = Path(__file__).parents[2] / "app" / "config"


def _database_url(root, **env):
    """DATABASE_URL as a program in a copy of the project sees it."""
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from app.config import get_config; print(get_config().DATABASE_URL)",
        ],
        cwd=root / "backend",
        env={k: v for k, v in os.environ.items() if k != "DATABASE_URL"} | env,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def test_config_reads_the_project_env_file(tmp_path):
    shutil.copytree(CONFIG, tmp_path / "backend" / "app" / "config")
    (tmp_path / ".env").write_text("DATABASE_URL=postgresql://from-the-file/x\n")

    assert _database_url(tmp_path) == "postgresql://from-the-file/x"
    # Compose and run_worker.sh set their own.
    assert _database_url(tmp_path, DATABASE_URL="postgresql://set/x") == (
        "postgresql://set/x"
    )

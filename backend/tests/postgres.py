"""A throwaway PostgreSQL database for one pytest process.

With TEST_DATABASE_URL set (CI), the database is created on that server.
Otherwise a temporary cluster is started with the local `initdb` and `pg_ctl`,
listening on a Unix socket only. Either way no existing database is touched.
"""

import os
import shutil
import subprocess
import tempfile
from typing import Callable, Tuple

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


def start_test_database() -> Tuple[str, Callable[[], None]]:
    """Create an empty database. Returns its URL and a function that removes it."""
    server_url = os.environ.get("TEST_DATABASE_URL")
    if server_url:
        return _create_on_server(server_url)
    return _start_cluster()


def _create_on_server(server_url: str) -> Tuple[str, Callable[[], None]]:
    name = f"okstudio_tests_{os.getpid()}"
    admin = create_engine(server_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
        conn.execute(text(f"ALTER DATABASE \"{name}\" SET lock_timeout = '10s'"))

    def remove() -> None:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        admin.dispose()

    url = make_url(server_url).set(database=name)
    return url.render_as_string(hide_password=False), remove


def _start_cluster() -> Tuple[str, Callable[[], None]]:
    if not shutil.which("initdb") or not shutil.which("pg_ctl"):
        raise RuntimeError(
            "The backend tests need PostgreSQL: install it (for initdb and pg_ctl) "
            "or set TEST_DATABASE_URL to a server you can create databases on."
        )
    root = tempfile.mkdtemp(prefix="okstudio-pg-")
    data = os.path.join(root, "data")

    def run(*command: str) -> None:
        subprocess.run(command, check=True, stdout=subprocess.DEVNULL)

    run("initdb", "-D", data, "-U", "postgres", "--auth=trust", "--encoding=UTF8")
    # No TCP, and no fsync: the data is deleted when the tests end.
    options = f"-k {root} -c listen_addresses='' -c fsync=off -c lock_timeout=10s"
    run(
        "pg_ctl",
        "-D",
        data,
        "-l",
        os.path.join(root, "log"),
        "-o",
        options,
        "-w",
        "start",
    )

    def remove() -> None:
        run("pg_ctl", "-D", data, "-m", "immediate", "-w", "stop")
        shutil.rmtree(root, ignore_errors=True)

    return f"postgresql+psycopg2://postgres@/postgres?host={root}", remove

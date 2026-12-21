"""
Pytest configuration and shared fixtures for Open Karaoke Studio backend tests.
"""

import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.orm import close_all_sessions

# Add the backend path for imports
backend_path = str(Path(__file__).parent.parent)
if backend_path not in sys.path:
    sys.path.insert(0, backend_path)

from tests.postgres import start_test_database

# Point the app's global engine at a throwaway database BEFORE any app module is
# imported: app/db/database.py builds its engine from config.DATABASE_URL at
# import time, and code that uses SessionLocal or get_db_session() directly
# (jobs, repositories, several API modules) bypasses FastAPI dependency
# overrides entirely. Without this, those paths write to the real development
# database.
os.environ["DATABASE_URL"], _remove_test_database = start_test_database()
atexit.register(_remove_test_database)

# Same for the song library: BaseConfig reads LIBRARY_DIR at import time, and
# endpoints like POST /api/songs create a song folder through FileService. Left
# unset, every test run leaves empty folders in the real library.
_TEST_LIBRARY_DIR = tempfile.mkdtemp(prefix="okstudio-tests-library-")
os.environ["LIBRARY_DIR"] = _TEST_LIBRARY_DIR

# And the log files: app/main.py and celery_app.py configure logging at import
# time, and without this every run adds the tests' deliberate failures (and
# every TestClient request) to the real app.log and celery.log.
_TEST_LOG_DIR = tempfile.mkdtemp(prefix="okstudio-tests-logs-")
os.environ["LOG_DIR"] = _TEST_LOG_DIR

from app.db.database import SessionLocal as _SessionLocal
from app.db.database import engine as _global_engine
from app.db.models import Base

# Alembic manages the real schema, but the throwaway test database needs its
# tables created directly.
Base.metadata.create_all(_global_engine)


def _empty_all_tables_sql() -> str:
    """One statement batch that empties every table and restarts its ids.

    DELETE, child tables first, is far quicker than TRUNCATE on the near-empty
    tables a test leaves behind.
    """
    tables = list(reversed(Base.metadata.sorted_tables))
    statements = [f'DELETE FROM "{table.name}"' for table in tables]
    statements += [
        f"SELECT setval(pg_get_serial_sequence('{table.name}', "
        f"'{column.name}'), 1, false)"
        for table in tables
        for column in table.primary_key
        if table.autoincrement_column is column
    ]
    return "; ".join(statements)


_EMPTY_ALL_TABLES = _empty_all_tables_sql()


@pytest.fixture(autouse=True)
def _clean_global_db():
    """Truncate the global engine's tables after each test.

    Covers any code path that wrote through SessionLocal/get_db_session
    instead of an overridden get_db dependency.
    """
    yield
    # A session a test left open holds locks that would block the truncate.
    close_all_sessions()
    with _global_engine.begin() as conn:
        conn.exec_driver_sql(_EMPTY_ALL_TABLES)


@pytest.fixture(autouse=True)
def _no_real_celery():
    """Keep every test off the real job queue.

    The dev workers listen on the broker the tests are configured with, so a
    task a test forgot to mock would run there, against the dev database.
    Tests that care what was sent patch these themselves, on top of this.
    """
    from unittest.mock import MagicMock, patch

    from app.jobs.celery_app import celery

    with (
        patch.object(celery, "send_task", MagicMock(name="send_task")),
        patch.object(celery.control, "revoke", MagicMock(name="revoke")),
        # The same broker holds the keys that mark a song step as in flight.
        patch("app.jobs.song_steps._redis", MagicMock(name="redis")),
    ):
        yield


def pytest_sessionfinish(session, exitstatus):
    """Remove the throwaway library and log folders."""
    shutil.rmtree(_TEST_LIBRARY_DIR, ignore_errors=True)
    shutil.rmtree(_TEST_LOG_DIR, ignore_errors=True)


@pytest.fixture(scope="function")
def test_db_session():
    """Session on the shared test database; _clean_global_db empties it afterwards."""
    session = _SessionLocal()
    try:
        yield session
    finally:
        session.close()


def create_test_app():
    """
    Create a minimal FastAPI app for testing that includes all routers.
    This is a factory function to allow fresh app instances for tests.
    """
    from fastapi import WebSocket
    from fastapi.middleware.cors import CORSMiddleware

    from app.api import (
        admin_router,
        albums_router,
        artists_router,
        demo_router,
        health_router,
        host_settings_router,
        jobs_router,
        lyrics_router,
        musicbrainz_router,
        performance_history_router,
        queue_router,
        session_playlist_router,
        sessions_router,
        songs_router,
        users_router,
        youtube_account_router,
        youtube_music_router,
        youtube_router,
    )
    from app.ws import (
        SessionConnectionManager,
        websocket_jobs_endpoint,
        websocket_unified_session_endpoint,
    )

    test_app = FastAPI(
        title="Open Karaoke Studio API (Test)",
        version="2.0.0-test",
    )
    manager = SessionConnectionManager()
    test_app.state.session_manager = manager

    test_app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Include all API routers
    test_app.include_router(admin_router)
    test_app.include_router(albums_router)
    test_app.include_router(artists_router)
    test_app.include_router(demo_router)
    test_app.include_router(health_router)
    test_app.include_router(songs_router)
    test_app.include_router(jobs_router)
    test_app.include_router(sessions_router)
    test_app.include_router(queue_router)
    test_app.include_router(youtube_account_router)
    test_app.include_router(youtube_router)
    test_app.include_router(youtube_music_router)
    test_app.include_router(lyrics_router)
    test_app.include_router(users_router)
    test_app.include_router(performance_history_router)
    test_app.include_router(host_settings_router)
    test_app.include_router(musicbrainz_router)
    test_app.include_router(session_playlist_router)

    # WebSocket routes
    @test_app.websocket("/ws/jobs")
    async def jobs_ws(websocket: WebSocket):
        await websocket_jobs_endpoint(websocket, manager)

    # Must mirror the production registration in app/main.py exactly - this route
    # previously declared a device_id query param that main.py did not, which hid a
    # production bug from every test.
    @test_app.websocket("/ws/session/{session_id}")
    async def unified_session_ws(websocket: WebSocket, session_id: str):
        await websocket_unified_session_endpoint(websocket, session_id, manager)

    # Root endpoint for testing
    @test_app.get("/")
    async def root():
        return {
            "message": "Open Karaoke Studio FastAPI Backend",
            "version": "2.0.0",
            "api_endpoints": {
                "songs": "/api/songs",
                "jobs": "/api/jobs",
                "sessions": "/api/sessions",
                "queue": "/api/karaoke-queue",
                "youtube": "/api/youtube",
                "youtube_music": "/api/youtube-music",
                "lyrics": "/api/lyrics",
                "users": "/api/users",
            },
            "websockets": {
                "jobs": "/ws/jobs",
                "session": "/ws/session/{session_id}",
            },
        }

    return test_app


@pytest.fixture(scope="function")
def temp_library_dir():
    """Create temporary directory for file operations"""
    with tempfile.TemporaryDirectory() as temp_dir:
        yield Path(temp_dir)

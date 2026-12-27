"""The models the frontend's types are generated from."""

from typing import get_args

import pytest
from fastapi.responses import Response
from fastapi.routing import APIRoute
from pydantic import ValidationError
from scripts.export_api_schema import SCHEMA_FILE, render_schema

from app.main import app
from app.schemas.admin import JobKind
from app.schemas.lyrics import WordAlignment
from app.schemas.song import SongSummary
from app.schemas.ws import (
    PerformanceControlName,
    PerformanceControls,
    SessionClientMessage,
)
from app.services.batch_jobs import JOBS

API_ROUTES = [
    route
    for route in app.routes
    if isinstance(route, APIRoute) and route.path.startswith("/api/")
]


def test_the_exported_schema_is_up_to_date():
    assert (
        SCHEMA_FILE.read_text(encoding="utf-8") == render_schema()
    ), "The API's models changed. Run `pnpm run types:api` in frontend/."


def test_every_route_says_what_it_returns():
    def is_file_or_redirect(route):
        cls = route.response_class
        return isinstance(cls, type) and issubclass(cls, Response)

    untyped = [
        f"{sorted(route.methods)} {route.path}"
        for route in API_ROUTES
        if route.response_model is None
        and route.status_code != 204
        and not is_file_or_redirect(route)
    ]
    assert untyped == []


def test_every_batch_job_has_a_kind():
    assert set(get_args(JobKind)) == set(JOBS)


def test_every_control_has_a_name():
    assert set(get_args(PerformanceControlName)) == set(
        PerformanceControls.model_fields
    )


def test_an_old_word_timing_still_reads():
    """The oldest ones have no breaks, and what's missing isn't sent as null."""
    old = {"words": [{"word": "Hi", "start": 1.0, "end": 2.0, "line_index": 0}]}
    assert WordAlignment.model_validate(old).model_dump(exclude_unset=True) == old


def test_a_status_the_app_no_longer_writes_still_reads():
    song = SongSummary(id="1", title="T", artist="A", status="finalizing")
    assert song.status == "finalizing"


@pytest.mark.parametrize(
    "message",
    [
        {"type": "presence", "visible": "yes"},
        {"type": "update_performance_control", "control": "is_playing", "value": 1},
        {"type": "open_lyrics_options", "mode": "sideways"},
        {"type": "from_a_newer_page"},
    ],
    ids=lambda message: message["type"],
)
def test_a_malformed_client_message_is_refused(message):
    with pytest.raises(ValidationError):
        SessionClientMessage.model_validate(message)

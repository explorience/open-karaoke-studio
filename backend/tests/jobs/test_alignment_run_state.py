"""What a page following a lyrics run is told, while it runs and after it ends."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.db.models import JobStatus
from app.jobs.lyrics_dispatch import alignment_run_state

SONG_ID = "song-run-state"
TASK_ID = "task-1"


def _state(*, celery_state="PENDING", result=None, job=None):
    run = SimpleNamespace(
        successful=lambda: celery_state == "SUCCESS",
        failed=lambda: celery_state == "FAILURE",
        result=result,
    )
    with (
        patch("app.jobs.lyrics_dispatch.celery.AsyncResult", return_value=run),
        patch("app.jobs.lyrics_dispatch.JobRepository") as jobs,
    ):
        jobs.return_value.get_by_id.return_value = job
        return alignment_run_state(SONG_ID, TASK_ID)


def _job(status, task_id=TASK_ID):
    return SimpleNamespace(status=status, task_id=task_id)


@pytest.mark.parametrize(
    "status, state",
    [
        (JobStatus.PENDING, "queued"),
        (JobStatus.PROCESSING, "working"),
        (JobStatus.FAILED, "failed"),
    ],
)
def test_an_unfinished_run_is_read_from_its_job(status, state):
    assert _state(job=_job(status))["state"] == state


@pytest.mark.parametrize(
    "result, state",
    [
        ({"status": "ok"}, "done"),
        ({"status": "no_lyrics"}, "done"),
        ({"status": "no_result", "errors": 0}, "done"),
        ({"status": "no_result", "errors": 2}, "failed"),
        ({"status": "transcription_failed"}, "failed"),
        ({"status": "gpu_full"}, "failed"),
    ],
)
def test_a_finished_run_is_read_from_its_result(result, state):
    ended = _state(celery_state="SUCCESS", result={"song_id": SONG_ID, **result})
    assert ended == {"state": state, "outcome": result["status"], "taskId": TASK_ID}


def test_a_crashed_task_failed():
    assert _state(celery_state="FAILURE", result=ValueError("x"))["state"] == "failed"


def test_a_run_taken_off_the_queue_is_unknown():
    assert _state(job=None)["state"] == "unknown"


@pytest.mark.parametrize(
    "ending",
    [
        {},
        {
            "celery_state": "SUCCESS",
            "result": {"song_id": SONG_ID, "status": "superseded"},
        },
    ],
)
def test_a_replaced_run_hands_over_to_the_new_one(ending):
    replacement = _job(JobStatus.PROCESSING, task_id="task-2")
    assert _state(job=replacement, **ending) == {
        "state": "working",
        "outcome": None,
        "taskId": "task-2",
    }


def test_another_songs_task_says_nothing():
    other = {"song_id": "song-other", "status": "ok"}
    assert _state(celery_state="SUCCESS", result=other)["state"] == "unknown"

"""Separating a playable song again: its old stems stay until the new ones are done."""

from unittest.mock import patch

import pytest

from app.db.models import Job, JobStatus, JobStep
from app.jobs.audio_tasks import process_audio_job
from app.jobs.stems import REPROCESS_DIR_NAME
from app.jobs.task_queue import task_queue
from app.repositories import JobRepository
from app.services.jobs_service import JobsService
from app.utils.cleanup_jobs import recover_tasks

AUDIO = ("audio", "audio_backfill")
OLD_STEMS = ("vocals.mp3", "instrumental.mp3", "backing_vocals.mp3")


@pytest.fixture
def song_dir(library):
    folder = library / "song-1"
    folder.mkdir()
    (folder / "original.mp3").write_text("original")
    for name in OLD_STEMS:
        (folder / name).write_text("old")
    return folder


@pytest.fixture
def queue_reprocess(add_song):
    def _queue(engine_type="three_track"):
        """As the reprocess endpoint leaves things; `engine_type` is the song's."""
        add_song("song-1", status="processing", engine_type=engine_type)
        task_id = task_queue.send_task("process_audio_job", args=["job-1"])
        JobRepository().create(
            Job(
                id="job-1",
                filename="original.mp3",
                status=JobStatus.PENDING,
                step=JobStep.SEPARATE,
                song_id="song-1",
                task_id=task_id,
            )
        )
        return task_id

    return _queue


@pytest.fixture
def separation():
    with (
        patch("app.jobs.audio_tasks.run_separation_with_fallback") as separation,
        patch("app.jobs.audio_tasks._dispatch_vocals_ready_tasks") as vocals_ready,
        patch("app.jobs.audio_tasks._dispatch_stems_ready_tasks"),
        patch("app.jobs.audio_tasks.send_song_step"),
        patch("librosa.get_duration", return_value=191.0),
    ):
        separation.vocals_ready = vocals_ready
        yield separation


def _stems(folder):
    return {name: (folder / name).read_text() for name in OLD_STEMS}


def test_cancelling_before_it_starts_leaves_the_song_playable(
    queue_reprocess, song_dir, fetch_song
):
    task_id = queue_reprocess()

    assert JobsService().cancel_job("job-1") is True

    assert task_queue.outcome(task_id).status == "cancelled"
    song = fetch_song("song-1")
    assert (song.status, song.error_message) == ("processed", None)


def test_cancelling_halfway_leaves_the_old_stems(queue_reprocess, song_dir, fetch_song):
    queue_reprocess()
    task_queue.claim(AUDIO)
    staging = song_dir / REPROCESS_DIR_NAME
    staging.mkdir()
    (staging / "vocals.mp3").write_text("half")

    JobsService().cancel_job("job-1")
    recover_tasks(AUDIO)

    assert fetch_song("song-1").status == "processed"
    assert set(_stems(song_dir).values()) == {"old"}
    assert not staging.exists()


@pytest.mark.parametrize("missing", ["engine_type", "instrumental.mp3"])
def test_a_song_without_finished_stems_fails_when_cancelled(
    queue_reprocess, song_dir, fetch_song, missing
):
    """Its audio was replaced (which clears engine_type), or it's a new song."""
    if missing == "engine_type":
        queue_reprocess(engine_type=None)
    else:
        queue_reprocess()
        (song_dir / missing).unlink()

    JobsService().cancel_job("job-1")

    assert fetch_song("song-1").status == "error"


def test_new_stems_replace_the_old_ones_once_they_are_all_made(
    queue_reprocess, song_dir, separation, fetch_song
):
    queue_reprocess()

    def separate(**kwargs):
        for name in ("vocals.mp3", "instrumental.mp3"):
            (kwargs["song_dir"] / name).write_text("new")
        assert set(_stems(song_dir).values()) == {"old"}
        assert kwargs["on_vocals_ready"] is None
        return True, "roformer"

    separation.side_effect = separate

    assert process_audio_job("job-1", "roformer")["status"] == "success"

    assert (song_dir / "vocals.mp3").read_text() == "new"
    assert (song_dir / "instrumental.mp3").read_text() == "new"
    assert not (song_dir / "backing_vocals.mp3").exists()
    assert not (song_dir / REPROCESS_DIR_NAME).exists()
    assert separation.vocals_ready.call_args.args[1] == song_dir / "vocals.mp3"
    song = fetch_song("song-1")
    assert (song.status, song.engine_type) == ("processed", "roformer")


def test_a_new_songs_lyrics_still_start_with_its_vocals(
    queue_reprocess, song_dir, separation
):
    queue_reprocess(engine_type=None)

    def separate(**kwargs):
        assert kwargs["song_dir"] == song_dir
        kwargs["on_vocals_ready"](song_dir / "vocals.mp3")
        return True, "three_track"

    separation.side_effect = separate

    assert process_audio_job("job-1")["status"] == "success"
    separation.vocals_ready.assert_called_once()

"""Tests for fail_interrupted_jobs, which fails the jobs a dead worker held."""

from datetime import timedelta

from app.db.models import Job, JobStatus, JobStep
from app.jobs.task_queue import task_queue
from app.repositories.job_repository import JobRepository
from app.utils.cleanup_jobs import (
    INTERRUPTED_ERROR,
    INTERRUPTED_SONG_MESSAGE,
    fail_interrupted_jobs,
)
from app.utils.clock import utc_now


def _add_job(job_id, status, step=None, song_id=None, task_id=None, age=timedelta()):
    JobRepository().create(
        Job(
            id=job_id,
            filename=f"{job_id}.mp3",
            status=status,
            step=step,
            song_id=song_id,
            task_id=task_id,
            created_at=utc_now() - age,
        )
    )


def test_fails_started_jobs_and_their_songs(add_song, fetch_song):
    add_song("song-1", status="processing")
    _add_job("separating", JobStatus.PROCESSING, JobStep.SEPARATE, "song-1")
    _add_job("downloading", JobStatus.DOWNLOADING, JobStep.DOWNLOAD)

    assert fail_interrupted_jobs(["audio"]) == 2

    jobs = JobRepository()
    for job_id in ("separating", "downloading"):
        job = jobs.get_job(job_id)
        assert job.status == JobStatus.FAILED
        assert job.error == INTERRUPTED_ERROR
        assert abs(job.completed_at - utc_now()) < timedelta(minutes=1)
    song = fetch_song("song-1")
    assert song.status == "error"
    assert song.error_message == INTERRUPTED_SONG_MESSAGE


def test_leaves_pending_jobs_whose_task_is_waiting():
    old = timedelta(hours=1)
    aligning = task_queue.send_task("align_song_lyrics", args=["song-1"])
    task_queue.send_task("process_audio_job", args=["by-argument"])
    _add_job("aligning", JobStatus.PENDING, JobStep.ALIGN, task_id=aligning, age=old)
    _add_job("by-argument", JobStatus.PENDING, JobStep.SEPARATE, age=old)

    assert fail_interrupted_jobs(["audio", "lyrics"]) == 0


def test_fails_pending_jobs_nothing_will_run():
    _add_job("lost", JobStatus.PENDING, JobStep.ALIGN, age=timedelta(hours=1))
    # Its task may be about to be queued.
    _add_job("just-added", JobStatus.PENDING, JobStep.ALIGN)

    assert fail_interrupted_jobs(["lyrics"]) == 1
    assert JobRepository().get_job("lost").status == JobStatus.FAILED
    assert JobRepository().get_job("just-added").status == JobStatus.PENDING


def test_only_touches_the_restarted_workers_queues():
    _add_job("separating", JobStatus.PROCESSING, JobStep.SEPARATE)
    _add_job("aligning", JobStatus.PROCESSING, JobStep.ALIGN)

    assert fail_interrupted_jobs(["lyrics"]) == 1
    jobs = JobRepository()
    assert jobs.get_job("aligning").status == JobStatus.FAILED
    assert jobs.get_job("separating").status == JobStatus.PROCESSING
    assert fail_interrupted_jobs(["enrichment"]) == 0


def test_failed_alignment_leaves_the_song_playable(add_song, fetch_song):
    add_song("song-1", status="processed")
    _add_job("aligning", JobStatus.PROCESSING, JobStep.ALIGN, "song-1")

    fail_interrupted_jobs(["lyrics"])

    assert fetch_song("song-1").status == "processed"


def test_leaves_finished_jobs_alone(add_song, fetch_song):
    add_song("song-1", status="processed")
    _add_job("done", JobStatus.COMPLETED, JobStep.SEPARATE, "song-1")
    _add_job("failed", JobStatus.FAILED, JobStep.ALIGN)
    _add_job("cancelled", JobStatus.CANCELLED)

    assert fail_interrupted_jobs(["audio", "enrichment", "lyrics"]) == 0

    jobs = JobRepository()
    assert jobs.get_job("done").status == JobStatus.COMPLETED
    assert jobs.get_job("failed").status == JobStatus.FAILED
    assert jobs.get_job("cancelled").status == JobStatus.CANCELLED
    assert fetch_song("song-1").status == "processed"


def test_the_lyrics_worker_fails_alignments_from_either_of_its_queues():
    _add_job("aligning", JobStatus.PROCESSING, JobStep.ALIGN, "song-1")

    assert fail_interrupted_jobs(["lyrics_backfill"]) == 1
    assert JobRepository().get_job("aligning").status == JobStatus.FAILED

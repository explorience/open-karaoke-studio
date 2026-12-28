"""Tests for the task queue: what runs next, and how a task ends."""

import threading
from datetime import timedelta

import pytest

from app.db.models import QueuedTask
from app.jobs.lane import run_task
from app.jobs.task_queue import (
    DEFAULT_QUEUE,
    LANES,
    TASK_QUEUES,
    Retry,
    current_request,
    task_queue,
)
from app.utils.cleanup_jobs import recover_tasks
from app.utils.clock import utc_now

LYRICS = ("lyrics", "lyrics_backfill")
ENRICHMENT = ("enrichment",)


@pytest.fixture
def define():
    """Define a task for one test."""
    names = []

    def _define(name, function, **options):
        names.append(name)
        return task_queue.task(name=name, **options)(function)

    yield _define
    for name in names:
        del task_queue.tasks[name]


def _claim_all(queues):
    claimed = []
    while task := task_queue.claim(queues):
        claimed.append(task.args[0])
    return claimed


class TestClaim:
    def test_oldest_first(self):
        for n in range(3):
            task_queue.send_task("align_song_lyrics", args=[n])

        assert _claim_all(LYRICS) == [0, 1, 2]

    def test_the_backfill_queue_waits_until_the_first_is_empty(self):
        task_queue.send_task("t", args=["library"], queue="lyrics_backfill")
        task_queue.send_task("t", args=["someone waiting"], queue="lyrics")

        assert _claim_all(LYRICS) == ["someone waiting", "library"]

    def test_only_its_own_queues(self):
        task_queue.send_task("t", args=["audio"], queue="audio")

        assert task_queue.claim(LYRICS) is None

    def test_a_task_waiting_out_a_retry_isnt_ready(self, db):
        task_id = task_queue.send_task("t", queue="lyrics")
        task_queue.claim(LYRICS)
        task_queue.requeue(task_id, countdown=60, retries=1)

        assert task_queue.has_waiting("lyrics") is False
        assert task_queue.claim(LYRICS) is None

        db.query(QueuedTask).update({"run_at": utc_now()})
        db.commit()
        assert task_queue.has_waiting("lyrics") is True
        assert task_queue.claim(LYRICS).retries == 1

    def test_no_task_is_claimed_twice(self):
        """Claims from many threads at once, as the enrichment lane's slots do."""
        for n in range(40):
            task_queue.send_task("t", args=[n], queue="enrichment")
        claimed = []
        start = threading.Barrier(8)

        def slot():
            start.wait()
            misses = 0
            while misses < 3:
                task = task_queue.claim(("enrichment",))
                if task is None:
                    misses += 1
                else:
                    claimed.append(task.args[0])

        slots = [threading.Thread(target=slot) for _ in range(8)]
        for thread in slots:
            thread.start()
        for thread in slots:
            thread.join()

        assert sorted(claimed) == list(range(40))


class TestCancel:
    def test_a_waiting_task_never_starts(self):
        task_id = task_queue.send_task("t", queue="lyrics")

        assert task_queue.cancel(task_id) == 1
        assert task_queue.claim(LYRICS) is None
        assert task_queue.outcome(task_id).status == "cancelled"

    def test_a_running_task_carries_on_unless_asked_to_stop(self):
        task_id = task_queue.send_task("t", queue="lyrics")
        task_queue.claim(LYRICS)

        assert task_queue.cancel([task_id]) == 0
        assert task_queue.lanes_to_stop() == set()

        task_queue.cancel(task_id, running=True)
        assert task_queue.lanes_to_stop() == {"lyrics"}

    def test_a_lane_running_several_tasks_is_never_stopped_for_one(self):
        task_id = task_queue.send_task("t", queue="enrichment")
        task_queue.claim(("enrichment",))

        task_queue.cancel(task_id, running=True)
        assert task_queue.lanes_to_stop() == set()

    def test_a_finished_task_is_left_as_it_ended(self):
        task_id = task_queue.send_task("t", queue="lyrics")
        task_queue.claim(LYRICS)
        task_queue.finish(task_id, result="aligned")

        task_queue.cancel(task_id, running=True)
        assert task_queue.outcome(task_id).status == "done"

    @pytest.mark.parametrize("ending", ["finish", "requeue"])
    def test_nothing_starts_until_a_cancelled_task_is_settled(self, ending):
        """Else the kill would hit the next song, or a retry would bring the
        cancelled one back."""
        task_id = task_queue.send_task("t", queue="lyrics")
        following = task_queue.send_task("t", queue="lyrics")
        task_queue.claim(LYRICS)
        task_queue.cancel(task_id, running=True)

        if ending == "finish":
            task_queue.finish(task_id)
        else:
            task_queue.requeue(task_id, countdown=0, retries=1)

        assert task_queue.lanes_to_stop() == {"lyrics"}
        assert task_queue.claim(LYRICS) is None

        recover_tasks(LYRICS)
        assert task_queue.outcome(task_id).status == "cancelled"
        assert task_queue.lanes_to_stop() == set()
        assert task_queue.claim(LYRICS).id == following


class TestAfterACrash:
    def test_one_crashing_task_doesnt_fail_the_ones_beside_it(self):
        ids = [task_queue.send_task("t", queue="enrichment") for _ in range(3)]
        culprit, *others = ids
        for _ in ids:
            task_queue.claim(ENRICHMENT)
        recover_tasks(ENRICHMENT)

        # Its second try, alone among the crashed ones.
        assert task_queue.claim(ENRICHMENT).id == culprit
        assert task_queue.claim(ENRICHMENT) is None
        recover_tasks(ENRICHMENT)
        assert task_queue.outcome(culprit).status == "failed"

        for task_id in others:
            assert task_queue.claim(ENRICHMENT).id == task_id
            task_queue.finish(task_id)
            assert task_queue.outcome(task_id).status == "done"

    def test_tasks_that_never_crashed_dont_wait(self):
        task_queue.send_task("t", queue="enrichment")
        task_queue.claim(ENRICHMENT)
        recover_tasks(ENRICHMENT)
        crashed = task_queue.claim(ENRICHMENT)
        fresh = task_queue.send_task("t", queue="enrichment")

        assert crashed.crashes == 1
        assert task_queue.claim(ENRICHMENT).id == fresh


class TestRunTask:
    def _run(self, name, *args, **kwargs):
        task_id = task_queue.send_task(name, args=args, kwargs=kwargs, queue="lyrics")
        run_task(task_queue.claim(LYRICS))
        return task_queue.outcome(task_id)

    def test_keeps_what_it_returned(self, define):
        define("add", lambda a, b=0: {"sum": a + b})

        outcome = self._run("add", 2, b=3)

        assert (outcome.status, outcome.result) == ("done", {"sum": 5})

    def test_a_result_that_isnt_json_is_kept_as_text(self, define, tmp_path):
        define("path", lambda: tmp_path)

        assert self._run("path").result == str(tmp_path)

    def test_what_postgres_refuses_is_dropped_not_retried_forever(self, define):
        define("scored", lambda: {"score": float("nan"), "lines": 3})
        assert self._run("scored").result == {"score": None, "lines": 3}

        broken = task_queue.send_task("broken", queue="lyrics")
        task_queue.claim(LYRICS)
        task_queue.finish(broken, error="bad tag \x00 in \udcff.mp3")
        assert task_queue.outcome(broken).error == "bad tag  in ?.mp3"

    def test_an_error_fails_it_and_not_the_lane(self, define):
        def boom():
            raise ValueError("no such song")

        define("boom", boom)

        outcome = self._run("boom")

        assert (outcome.status, outcome.error) == ("failed", "ValueError: no such song")

    def test_a_task_nobody_defined_fails(self):
        assert "No task called typo" in self._run("typo").error

    def test_a_retry_puts_it_back_under_the_same_id(self, define):
        seen = []

        def busy(task):
            seen.append((task.request.id, task.request.retries))
            if task.request.retries < 2:
                task.retry(countdown=0)
            return "done"

        define("busy", busy, bind=True, max_retries=2)
        task_id = task_queue.send_task("busy", queue="lyrics")
        while claimed := task_queue.claim(LYRICS):
            run_task(claimed)

        assert seen == [(task_id, 0), (task_id, 1), (task_id, 2)]
        assert task_queue.outcome(task_id).result == "done"

    def test_the_last_retry_fails_with_the_real_cause(self, define):
        define(
            "full",
            lambda task: task.retry(countdown=0, exc=MemoryError("GPU full")),
            bind=True,
            max_retries=0,
        )

        assert self._run("full").error == "MemoryError: GPU full"

    def test_a_task_called_from_a_task_isnt_the_queued_one(self, define):
        inner = define("inner", lambda task: task.request.id, bind=True)
        define("outer", lambda: [inner(), current_request().id])

        task_id = task_queue.send_task("outer", queue="lyrics")
        run_task(task_queue.claim(LYRICS))

        assert task_queue.outcome(task_id).result == [None, task_id]

    def test_retry_raises_when_called_directly(self, define):
        task = define(
            "t", lambda task: task.retry(countdown=5), bind=True, max_retries=1
        )

        with pytest.raises(Retry) as raised:
            task()
        assert raised.value.countdown == 5


def test_every_task_goes_on_a_queue_a_lane_serves():
    from app.jobs.lane import load_tasks

    load_tasks()
    served = {queue for lane in LANES for queue in lane.queues}

    assert set(TASK_QUEUES.values()) | {DEFAULT_QUEUE} <= served
    # A renamed task would quietly fall back to the default queue.
    assert set(TASK_QUEUES) <= set(task_queue.tasks)


def test_every_batch_job_names_a_real_task():
    from app.jobs.lane import load_tasks
    from app.services.batch_jobs import JOBS

    load_tasks()
    for job in JOBS.values():
        assert job.task_name in task_queue.tasks
        assert job.song_task is None or job.song_task in task_queue.tasks


def test_old_finished_tasks_are_deleted(db):
    old = task_queue.send_task("t", queue="lyrics")
    task_queue.cancel(old)
    db.query(QueuedTask).update({"finished_at": utc_now() - timedelta(days=8)})
    db.commit()
    recent = task_queue.send_task("t", queue="lyrics")
    task_queue.cancel(recent)
    waiting = task_queue.send_task("t", queue="lyrics")

    assert task_queue.delete_old() == 1
    assert task_queue.outcome(old) is None
    assert task_queue.outcome(recent) and task_queue.outcome(waiting)

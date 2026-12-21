"""Send a song's enrichment steps, at most one queue-time run per step.

A step is a batch job with a per-song task (app.services.batch_jobs). Two
callers send one: a song's own pipeline, which always wants it run, and the
queue-time update (app.jobs.song_updates), which only wants it when nothing
is already on the way.
"""

from .task_queue import task_queue


def send_song_step(kind: str, song_id: str, *, force: bool = False) -> bool:
    """Queue update_song_step for one step of one song; returns whether it was sent.

    Without `force`, a step already queued or running for the song isn't sent
    again, and the task checks the song still needs it when it starts. With
    `force` (the song's own pipeline, whose audio or lyrics just changed) it
    is always sent and always runs.
    """
    key = f"song-step:{kind}:{song_id}"
    if not force and task_queue.is_on_its_way(key):
        return False
    task_queue.send_task(
        "update_song_step",
        args=[kind, song_id],
        kwargs={"force": force},
        dedupe_key=key,
    )
    return True

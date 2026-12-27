"""Whole records for stubs: responses are checked against their models."""


def alignment_queued(**fields) -> dict:
    """What `enqueue_song_alignment` returns."""
    return {
        "jobId": "lyrics-align:song-1",
        "taskId": "task-1",
        "songId": "song-1",
        "status": "pending",
        "dispatched": True,
        "includeRemote": True,
        "source": None,
        "language": None,
        "message": "Lyrics alignment queued",
        **fields,
    }


def artist_credits_report(**fields) -> dict:
    """What a credits rebuild that changed nothing saves."""
    numbers = {
        "songs": 0,
        "songsWithRecording": 0,
        "artists": 0,
        "artistsLinked": 0,
        "artistsLinkedToNothing": 0,
        "featuredOnly": 0,
        "featuredOnlyOnOneSong": 0,
        "groupedGuestCredits": 0,
        "featInTitle": 0,
        "aliases": 0,
        "songsWithShow": 0,
    }
    return {
        "mode": "preview",
        "before": numbers,
        "after": numbers,
        "songs": {"counts": {}, "changed": []},
        "merges": [],
        "renames": [],
        "deleted": {"count": 0, "names": []},
        "unsure": {"count": 0, "songs": []},
        "disagree": {"count": 0, "songs": []},
        "shows": {"counts": {}, "changed": []},
        **fields,
    }

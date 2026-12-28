"""The separated tracks in a song's folder, and replacing them safely.

A playable song's new stems are made in a staging folder and moved over the
old ones once they're all there, so stopping the work at any point leaves the
song as it was. Imports no audio code: the worker's supervisor uses it too.
"""

import shutil
from pathlib import Path
from typing import Any

STEM_FILES = ("vocals.mp3", "instrumental.mp3", "backing_vocals.mp3")
REQUIRED_STEMS = ("vocals.mp3", "instrumental.mp3")
REPROCESS_DIR_NAME = ".new_stems"


def _song_dir(song_id: str) -> Path:
    from app.config import get_config

    return Path(get_config().BASE_LIBRARY_DIR) / song_id


def has_finished_stems(song: Any) -> bool:
    """Whether the song can be sung with the stems it has.

    `engine_type` is saved when a separation finishes and cleared when the
    song's audio is replaced, so without it the files may be half written or
    belong to other audio.
    """
    if not song.engine_type:
        return False
    song_dir = _song_dir(song.id)
    return all((song_dir / name).exists() for name in REQUIRED_STEMS)


def missing_stems(folder: Path) -> list[str]:
    return [name for name in REQUIRED_STEMS if not (folder / name).exists()]


def move_stems_into_place(staging: Path, song_dir: Path) -> None:
    """Move new stems over the old ones, each in a single rename.

    A file the TV is already streaming keeps playing from the old copy. A stem
    the new separation didn't write (an engine without backing vocals) is
    removed, so the folder never mixes old and new.
    """
    for name in STEM_FILES:
        new = staging / name
        if new.exists():
            new.replace(song_dir / name)
        else:
            (song_dir / name).unlink(missing_ok=True)


def delete_unfinished_reprocess(song_id: str) -> None:
    """Remove what a stopped reprocess left behind. Only once it has stopped."""
    shutil.rmtree(_song_dir(song_id) / REPROCESS_DIR_NAME, ignore_errors=True)

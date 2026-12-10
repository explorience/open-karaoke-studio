#!/usr/bin/env python3
"""Download JamendoLyrics MultiLang from Hugging Face into results/data/.

Gets the song list, the audio, the lyrics and the hand-marked word times.
Files already there are skipped, so it can be run again after a failure.

    python scripts/experiments/jamendo_benchmark/download.py
"""

from __future__ import annotations

import logging
import sys
import urllib.parse
import urllib.request
from pathlib import Path

from common import DATA_DIR, HF_BASE, load_songs

logger = logging.getLogger("jamendo_download")


def fetch(remote: str, local: Path) -> None:
    if local.exists() and local.stat().st_size > 0:
        return
    local.parent.mkdir(parents=True, exist_ok=True)
    url = f"{HF_BASE}/{urllib.parse.quote(remote)}"
    tmp = local.with_name(local.name + ".part")
    with urllib.request.urlopen(url, timeout=120) as response, tmp.open("wb") as out:
        while chunk := response.read(1 << 16):
            out.write(chunk)
    tmp.replace(local)
    logger.info("Downloaded %s", remote)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    fetch("JamendoLyrics.csv", DATA_DIR / "JamendoLyrics.csv")
    fetch("LICENSE", DATA_DIR / "LICENSE")
    songs = load_songs()
    failed = []
    for song in songs:
        name = song.song_id
        try:
            # The top-level mp3/ files are symlinks into the language subsets.
            fetch(f"subsets/{song.language}/mp3/{name}.mp3", song.mp3_path)
            fetch(f"lyrics/{name}.txt", song.lyrics_path)
            fetch(f"lyrics/{name}.words.txt", song.words_path)
            fetch(f"annotations/words/{name}.csv", song.annotation_path)
        except Exception:
            logger.exception("Failed: %s", name)
            failed.append(name)
    logger.info("%d songs, %d failed", len(songs), len(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

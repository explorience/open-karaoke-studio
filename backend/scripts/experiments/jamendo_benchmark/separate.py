#!/usr/bin/env python3
"""Separate every benchmark song the way the app does, into results/stems/.

Three sets of "vocals" folders, each laid out like a library song folder so the
app's lyrics functions read them as they read a song's:

- separated/<song>/: the app's three_track engine, so vocals.mp3 (lead),
  backing_vocals.mp3 and instrumental.mp3. What the app aligns against.
- lead_only/<song>/: vocals.mp3 alone (a link to the separated lead), so
  alignment and transcription hear the lead without the backing vocals.
- mix/<song>/: vocals.mp3 is the unseparated song, no separation at all.

Songs already separated are skipped. The GPU is shared with the dev and prod
workers; run when they're idle, and run again to pick up songs that failed.

    python scripts/experiments/jamendo_benchmark/separate.py
"""

from __future__ import annotations

import gc
import logging
import sys
import time

from common import load_songs, stems_dir

logger = logging.getLogger("jamendo_separate")

STEM_FILES = ("vocals.mp3", "backing_vocals.mp3", "instrumental.mp3")


def link(target, link_path) -> None:
    link_path.parent.mkdir(parents=True, exist_ok=True)
    if link_path.is_symlink() or link_path.exists():
        link_path.unlink()
    link_path.symlink_to(target.resolve())


def main() -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s"
    )
    import torch

    from app.services.separation_engines.three_track import separate_with_three_track

    songs = load_songs()
    failed = []
    for number, song in enumerate(songs, 1):
        out = stems_dir("separated", song)
        if not all((out / name).exists() for name in STEM_FILES):
            out.mkdir(parents=True, exist_ok=True)
            logger.info("[%d/%d] Separating %s", number, len(songs), song.song_id)
            started = time.perf_counter()
            try:
                ok = separate_with_three_track(
                    input_path=song.mp3_path,
                    song_dir=out,
                    status_callback=lambda message: logger.debug(message),
                )
            except Exception:
                logger.exception("Separation failed: %s", song.song_id)
                ok = False
            finally:
                gc.collect()
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            if not ok:
                failed.append(song.song_id)
                continue
            logger.info("  done in %.0f s", time.perf_counter() - started)
        link(out / "vocals.mp3", stems_dir("lead_only", song) / "vocals.mp3")
        link(song.mp3_path, stems_dir("mix", song) / "vocals.mp3")
    logger.info("%d songs, %d failed: %s", len(songs), len(failed), failed)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

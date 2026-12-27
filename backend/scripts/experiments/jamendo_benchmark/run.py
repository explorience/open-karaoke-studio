#!/usr/bin/env python3
"""Time every benchmark song's lyrics with the app's own code, one condition at a time.

The app's path for lyrics with no line times (a plain lyrics page) is the
"recording" path in jobs/lyrics_heard_tasks.build_copies:

    transcribe the vocals            lyrics_transcription.transcribe_lyrics_from_vocals
    find the lines it clearly heard  lyrics_retiming.plan_retiming
    align each run of lines          lyrics_alignment.align_line_chunks
    LRC from the aligned lines       lyrics_retiming.lrc_from_aligned_lines
    align that LRC, fill gaps        align_lyrics_to_vocals + lyrics_heard.with_every_word

That is the same task the published systems do on this dataset: audio and
lyrics text in, a start time for every word out. Each condition changes one
input so the report shows what each part is worth:

    app             separated lead + backing, the app's transcriber (turbo on a GPU)
    lead_only       the lead stem alone, for transcription and alignment
    small_asr       Whisper small finds the lines instead of turbo
    lead_only_small both of the above
    no_separation   the unseparated song in place of the vocals
    given_lines     the hand-marked line starts as an LRC, aligned the way the app
                    aligns a synced LRC: words within known lines (an upper bound
                    on the word placement, not a fair comparison)

Results land in results/runs/<condition>/<song>.json; transcripts are cached in
results/transcripts/. Songs already done are skipped; --retry-failed reruns
errors, --force reruns everything.

    python scripts/experiments/jamendo_benchmark/run.py app
    python scripts/experiments/jamendo_benchmark/run.py --all
"""

from __future__ import annotations

import argparse
import gc
import logging
import sys
import time
from dataclasses import dataclass
from typing import Any, Optional

from common import (
    TRANSCRIPTS_DIR,
    Song,
    load_songs,
    lyrics_lines,
    read_json,
    reference_words,
    run_path,
    stems_dir,
    write_json,
)

logger = logging.getLogger("jamendo_run")


@dataclass(frozen=True)
class Condition:
    stems: str  # a results/stems/ folder
    asr_model: Optional[str]  # None: the app's choice
    mode: str  # "recording" | "given_lines"
    description: str


CONDITIONS: dict[str, Condition] = {
    "app": Condition(
        "separated", None, "recording", "The app: lead + backing, turbo transcriber"
    ),
    "lead_only": Condition(
        "lead_only", None, "recording", "Lead stem only (no backing vocals)"
    ),
    "small_asr": Condition(
        "separated", "small", "recording", "Whisper small finds the lines"
    ),
    "lead_only_small": Condition(
        "lead_only", "small", "recording", "Lead stem only + Whisper small"
    ),
    "no_separation": Condition(
        "mix", None, "recording", "No separation: the full song as the vocals"
    ),
    "given_lines": Condition(
        "separated",
        None,
        "given_lines",
        "Hand-marked line starts given (upper bound)",
    ),
}


def free_gpu() -> None:
    gc.collect()
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except ImportError:
        pass


def transcript(song: Song, condition: Condition) -> list[dict[str, Any]]:
    """The transcriber's timed words, cached per vocals folder and model."""
    from app.services.lyrics_transcription import transcribe_lyrics_from_vocals

    key = f"{condition.stems}__{condition.asr_model or 'app'}"
    path = TRANSCRIPTS_DIR / key / f"{song.song_id}.json"
    cached = read_json(path)
    if cached is not None:
        return cached["words"]
    result = transcribe_lyrics_from_vocals(
        stems_dir(condition.stems, song) / "vocals.mp3",
        language=song.language,
        model_name=condition.asr_model,
    )
    if result is None:
        raise RuntimeError("transcription returned nothing")
    words = [
        {"word": w["word"], "start": w["start"], "score": w.get("score") or 0.0}
        for w in result["alignment"]["words"]
    ]
    write_json(path, {"asr_model": result["asr_model"], "words": words})
    return words


def time_from_recording(song: Song, condition: Condition) -> dict[str, Any]:
    from app.jobs.lyrics_heard_tasks import MIN_MATCH_RATIO
    from app.jobs.lyrics_tasks import _format_synced_lyrics_for_storage
    from app.services.lyrics_alignment import (
        align_line_chunks,
        align_lyrics_to_vocals,
        shared_alignment_inputs,
    )
    from app.services.lyrics_heard import with_every_word
    from app.services.lyrics_retiming import (
        lrc_from_aligned_lines,
        lyrics_text_lines,
        plan_retiming,
    )

    vocals = stems_dir(condition.stems, song) / "vocals.mp3"
    lines = lyrics_text_lines("\n".join(lyrics_lines(song)), "plain")
    heard = transcript(song, condition)
    plan = plan_retiming(lines, heard)
    if plan is None or plan["match_ratio"] < MIN_MATCH_RATIO:
        # The app wouldn't time these lyrics from this recording at all.
        return {
            "status": "not_timed",
            "match_ratio": plan["match_ratio"] if plan else 0.0,
        }
    with shared_alignment_inputs():
        chunked = align_line_chunks(
            lines, plan["chunks"], vocals, language=song.language
        )
        lrc = lrc_from_aligned_lines(lines, chunked["words"]) if chunked else None
        if lrc is None:
            return {"status": "not_timed", "match_ratio": plan["match_ratio"]}
        lrc = _format_synced_lyrics_for_storage(lrc)
        alignment = align_lyrics_to_vocals(
            lrc, vocals, language=song.language, alignment_mode="heard_check"
        )
    if not alignment:
        return {"status": "not_timed", "match_ratio": plan["match_ratio"]}
    alignment = with_every_word(alignment, lrc)
    return {
        "status": "timed",
        "match_ratio": plan["match_ratio"],
        "anchor_count": plan["anchor_count"],
        "line_count": plan["line_count"],
        "lrc": lrc,
        "words": [
            [w["word"], w["start"], w["end"], w.get("score", 0.0)]
            for w in alignment["words"]
        ],
    }


def time_from_given_lines(song: Song, condition: Condition) -> dict[str, Any]:
    from app.services.lyrics_alignment import align_lyrics_to_vocals
    from app.services.lyrics_heard import with_every_word
    from app.services.lyrics_retiming import format_timestamp

    lines = lyrics_lines(song)
    starts: dict[int, float] = {}
    for word in reference_words(song):
        starts.setdefault(word.line_index, word.start)
    lrc = "\n".join(
        f"{format_timestamp(starts[index])}{line}" for index, line in enumerate(lines)
    )
    vocals = stems_dir(condition.stems, song) / "vocals.mp3"
    alignment = align_lyrics_to_vocals(lrc, vocals, language=song.language)
    if not alignment:
        return {"status": "not_timed"}
    alignment = with_every_word(alignment, lrc)
    return {
        "status": "timed",
        "lrc": lrc,
        "words": [
            [w["word"], w["start"], w["end"], w.get("score", 0.0)]
            for w in alignment["words"]
        ],
    }


def run_song(song: Song, condition: Condition) -> dict[str, Any]:
    started = time.perf_counter()
    result: dict[str, Any]
    try:
        if condition.mode == "given_lines":
            result = time_from_given_lines(song, condition)
        else:
            result = time_from_recording(song, condition)
    except Exception as exc:
        logger.exception("%s failed", song.song_id)
        result = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
    finally:
        free_gpu()
    result["seconds"] = round(time.perf_counter() - started, 1)
    return result


def run_condition(name: str, *, force: bool, retry_failed: bool) -> None:
    condition = CONDITIONS[name]
    songs = load_songs()
    for number, song in enumerate(songs, 1):
        path = run_path(name, song)
        done = read_json(path)
        if done is not None and not force:
            if not (retry_failed and done["status"] == "error"):
                continue
        if not (stems_dir(condition.stems, song) / "vocals.mp3").exists():
            logger.warning("No %s vocals for %s yet", condition.stems, song.song_id)
            continue
        result = run_song(song, condition)
        write_json(path, {"condition": name, "song_id": song.song_id, **result})
        logger.info(
            "[%s %d/%d] %s: %s (%.0f s)",
            name,
            number,
            len(songs),
            song.song_id,
            result["status"],
            result["seconds"],
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("conditions", nargs="*", help="condition names (--list)")
    parser.add_argument("--all", action="store_true", help="every condition")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--retry-failed", action="store_true")
    args = parser.parse_args()
    if args.list:
        for name, condition in CONDITIONS.items():
            print(f"{name:16} {condition.description}")
        return 0
    names = list(CONDITIONS) if args.all else args.conditions
    if not names:
        parser.error("name a condition, or --all")
    unknown = [name for name in names if name not in CONDITIONS]
    if unknown:
        parser.error(f"unknown condition(s): {', '.join(unknown)}")
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s"
    )
    for name in names:
        run_condition(name, force=args.force, retry_failed=args.retry_failed)
    return 0


if __name__ == "__main__":
    sys.exit(main())

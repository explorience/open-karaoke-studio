#!/usr/bin/env python3
"""Pick the test songs and transcribe each one three ways. Changes nothing in the app.

Known songs have good lyrics to score against; target songs are the ones on AI
lyrics that no source has lyrics for. Every model hears the lead and backing
vocals together, as the app does. Run from backend/, one model per process:

    python scripts/experiments/llm_lyrics/transcribe.py pick
    python scripts/experiments/llm_lyrics/transcribe.py small|turbo|qwen
    python scripts/experiments/llm_lyrics/transcribe.py small15|turbo15   (15 s chunks, not 30)
"""

import functools
import gc
import json
import os
import random
import sys
import tempfile
from pathlib import Path
from time import perf_counter

os.environ["PGOPTIONS"] = "-c default_transaction_read_only=on"
HERE = Path(__file__).resolve().parent
BACKEND_DIR = HERE.parents[2]
sys.path.insert(0, str(BACKEND_DIR))

import prod_quiet  # noqa: E402
from dotenv import load_dotenv  # noqa: E402

load_dotenv(BACKEND_DIR / ".env")

RESULTS = HERE / "results"
# LLM_LYRICS_SONGS=songs_new.json: 40 known songs not in songs.json, for checking a rule on unseen songs.
SONGS = RESULTS / os.environ.get("LLM_LYRICS_SONGS", "songs.json")
KNOWN = 40
MODELS = {
    "small": ("whisperx", "small"),
    "turbo": ("whisperx", "large-v3-turbo"),
    "small15": ("whisperx", "small"),
    "turbo15": ("whisperx", "large-v3-turbo"),
    "qwen": ("qwen3", "Qwen/Qwen3-ASR-1.7B"),
}
TARGET_TITLES = (
    "Don't Blink",
    "Only Love",
    "Only You",
    "London Sunshine",
    "Back in the Day",
    "Still Be Best Friends",
)


def pick() -> None:
    from app.config import get_config
    from app.db.database import get_db_session
    from app.db.models import DbSong

    library = Path(get_config().LIBRARY_DIR)
    rows = []
    with get_db_session() as session:
        for song in session.query(DbSong).filter(DbSong.synced_lyrics.isnot(None)):
            target = bool(song.lyrics_from_transcript)
            if target and song.title not in TARGET_TITLES:
                continue
            if not target:
                payload = json.loads(song.word_synced_lyrics or "{}")
                if (song.language or "en") != "en" or payload.get("mean_score", 0) < 0.5:
                    continue
                if not 90 <= (song.duration or 0) <= 420:
                    continue
            vocals = library / song.id / "vocals.mp3"
            if vocals.exists():
                rows.append(
                    dict(
                        id=song.id,
                        title=song.title,
                        artist=song.artist,
                        group="target" if target else "known",
                        vocals=str(vocals),
                        lyrics=None if target else song.synced_lyrics,
                    )
                )
    known = [r for r in rows if r["group"] == "known"]
    if SONGS.name != "songs.json":
        used = json.loads((RESULTS / "songs.json").read_text())
        seen = {r["artist"] for r in used}
        known = [r for r in known if r["artist"] not in seen]
        rows = []
    random.Random(7).shuffle(known)
    by_artist = {r["artist"]: r for r in known}
    chosen = [r for r in rows if r["group"] == "target"] + list(by_artist.values())[:KNOWN]
    SONGS.write_text(json.dumps(chosen, indent=1))
    for row in chosen:
        print(row["group"], row["artist"], "-", row["title"])


def run(model: str) -> None:
    import soundfile
    import torch
    from app.services.audio import load_sung_vocals
    from app.services.lyrics_transcription import transcribe_lyrics_from_vocals

    provider, model_name = MODELS[model]
    if model.endswith("15"):
        import whisperx.asr

        pipeline = whisperx.asr.FasterWhisperPipeline
        pipeline.transcribe = functools.partialmethod(pipeline.transcribe, chunk_size=15)
    out = RESULTS / model
    out.mkdir(exist_ok=True)
    for song in json.loads(SONGS.read_text()):
        path = out / f"{song['id']}.json"
        if path.exists():
            continue
        prod_quiet.wait()
        started = perf_counter()
        try:
            vocals = Path(song["vocals"])
            with tempfile.TemporaryDirectory() as folder:
                if provider == "qwen3":  # it hears the file it's given, so give it the mix
                    audio, rate = load_sung_vocals(vocals)
                    vocals = Path(folder) / "vocals.wav"
                    soundfile.write(vocals, audio, rate)
                got = transcribe_lyrics_from_vocals(
                    vocals,
                    language="en",
                    provider=provider,
                    model_name=model_name,
                    batch_size=1 if provider == "qwen3" else 4,  # 16 runs out of memory
                )
            if not got:
                raise RuntimeError("no transcript")
        except Exception as exc:
            print("FAILED", song["title"], repr(exc)[:200], flush=True)
        else:
            path.write_text(
                json.dumps(dict(lrc=got["synced_lyrics"], words=got["alignment"]["words"]))
            )
            print(model, song["title"], round(perf_counter() - started, 1), flush=True)
        gc.collect()
        torch.cuda.empty_cache()


if __name__ == "__main__":
    RESULTS.mkdir(exist_ok=True)
    pick() if sys.argv[1] == "pick" else run(sys.argv[1])

"""Shared pieces of the JamendoLyrics benchmark: paths, the song list, reference words."""

from __future__ import annotations

import csv
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

BENCH_DIR = Path(__file__).resolve().parent
BACKEND_DIR = BENCH_DIR.parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Gitignored (backend/scripts/experiments/**/results/): the audio and lyrics are
# Creative Commons licensed per song and stay on this machine.
RESULTS_DIR = BENCH_DIR / "results"
DATA_DIR = RESULTS_DIR / "data"
STEMS_DIR = RESULTS_DIR / "stems"
TRANSCRIPTS_DIR = RESULTS_DIR / "transcripts"
RUNS_DIR = RESULTS_DIR / "runs"

# The app's loggers write here, not into the dev server's logs/.
os.environ.setdefault("LOG_DIR", str(RESULTS_DIR / "logs"))

HF_BASE = "https://huggingface.co/datasets/jamendolyrics/jamendolyrics/resolve/main"
# The dataset's `Language` column, as the codes the app aligns in.
LANGUAGE_CODES = {"English": "en", "Spanish": "es", "German": "de", "French": "fr"}

# A word is on time when it starts within this of the hand-marked start
# (the paper's "percentage of correct onsets", PCO).
ON_TIME_SECONDS = 0.3


@dataclass(frozen=True)
class Song:
    song_id: str  # the dataset's file name without ".mp3"
    artist: str
    title: str
    language: str  # "en", "es", "de", "fr"
    genre: str
    license: str
    # The dataset's flags: lyrics sung over each other, several melodies at
    # once, singing without words.
    overlap: bool
    polyphonic: bool
    non_lexical: bool

    @property
    def mp3_path(self) -> Path:
        return DATA_DIR / "mp3" / f"{self.song_id}.mp3"

    @property
    def lyrics_path(self) -> Path:
        return DATA_DIR / "lyrics" / f"{self.song_id}.txt"

    @property
    def words_path(self) -> Path:
        return DATA_DIR / "lyrics" / f"{self.song_id}.words.txt"

    @property
    def annotation_path(self) -> Path:
        return DATA_DIR / "annotations" / "words" / f"{self.song_id}.csv"


def load_songs() -> list[Song]:
    path = DATA_DIR / "JamendoLyrics.csv"
    if not path.exists():
        raise SystemExit(f"No dataset at {DATA_DIR}; run download.py first")
    songs = []
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            songs.append(
                Song(
                    song_id=row["Filepath"].removesuffix(".mp3"),
                    artist=row["Artist"],
                    title=row["Title"],
                    language=LANGUAGE_CODES[row["Language"]],
                    genre=row["Genre"],
                    license=row["LicenseType"],
                    overlap=row["LyricOverlap"].lower() == "true",
                    polyphonic=row["Polyphonic"].lower() == "true",
                    non_lexical=row["NonLexical"].lower() == "true",
                )
            )
    return songs


@dataclass(frozen=True)
class RefWord:
    word: str
    start: float
    line_index: int  # line of the lyrics text, blank lines skipped


def reference_words(song: Song) -> list[RefWord]:
    """The hand-marked words in sung order, each with the lyrics line it's on.

    `words.txt` and the annotation CSV have one row per word, in the same order.
    The CSV marks the last word of each line, which gives the line breaks.
    """
    words = song.words_path.read_text(encoding="utf-8").split()
    rows = list(
        csv.DictReader(song.annotation_path.open(newline="", encoding="utf-8"))
    )
    if len(words) != len(rows):
        raise ValueError(
            f"{song.song_id}: {len(words)} words but {len(rows)} annotated starts"
        )
    result = []
    line_index = 0
    for word, row in zip(words, rows):
        result.append(RefWord(word, float(row["word_start"]), line_index))
        if row["line_end"].lower() != "nan":
            line_index += 1
    return result


def lyrics_lines(song: Song) -> list[str]:
    """The lyrics as the app gets a plain lyrics page: one sung line per row."""
    return [
        line.strip()
        for line in song.lyrics_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def stems_dir(stems: str, song: Song) -> Path:
    return STEMS_DIR / stems / song.song_id


def run_path(condition: str, song: Song) -> Path:
    return RUNS_DIR / condition / f"{song.song_id}.json"


def read_json(path: Path) -> Any:
    return json.loads(path.read_text()) if path.exists() else None


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    tmp.replace(path)

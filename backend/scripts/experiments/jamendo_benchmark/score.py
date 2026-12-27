#!/usr/bin/env python3
"""Score every condition's word times against the hand-marked ones.

The two metrics of Durand, Stoller & Ewert (ICASSP 2023), the paper that
released JamendoLyrics MultiLang:

- AAE: average absolute error of word start times, in seconds (lower is better)
- PCO: percentage of words that start within 0.3 s of the hand-marked start

The paper doesn't say whether it averages per song or over all words, so both
are reported: "per song" (each song's mean, then the mean over songs) and
"pooled" (every word counts once). Songs the app wouldn't time at all have no
word times; they're counted separately, and in "PCO, all songs" as 0%.

Writes results/report.md, results/per_song.csv and results/summary.json.

    python scripts/experiments/jamendo_benchmark/score.py
"""

from __future__ import annotations

import csv
import json
import re
import statistics
import sys
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any, Optional, Sequence

from common import (
    ON_TIME_SECONDS,
    RESULTS_DIR,
    RefWord,
    Song,
    load_songs,
    read_json,
    reference_words,
    run_path,
)
from run import CONDITIONS

# Published results on all 79 songs, Table 3 of the paper (AAE s, PCO %).
PUBLISHED = [
    ("GYL / NUS AutoLyricsAlign (trained on English)", 0.65, 73),
    ("Spotify M6 (trained on English)", 0.35, 89),
    ("Spotify M6 (trained on all four languages)", 0.29, 91),
    ("Spotify M6 language-conditioned (paper's best)", 0.18, 94),
]
PUBLISHED_SOURCE = "https://arxiv.org/abs/2306.07744"
# Within a second: the app's own "on time" for a lit word (lyrics_heard.ON_TIME_SECONDS).
KARAOKE_SECONDS = 1.0


def normalize(word: str) -> str:
    text = unicodedata.normalize("NFKC", word).lower()
    return re.sub(r"[^\w]", "", text)


def match_starts(
    ref: Sequence[RefWord], predicted: Sequence[Sequence[Any]]
) -> tuple[list[Optional[float]], int]:
    """A predicted start for each reference word, and how many matched by text.

    The app times the same words it was given, so they normally match one for
    one. Where they don't, a reference word takes the start of the predicted
    word before it (it has to be lit at some time; a missing word is an error,
    not a pass).
    """
    ref_tokens = [normalize(w.word) for w in ref]
    pred_tokens = [normalize(str(w[0])) for w in predicted]
    starts: list[Optional[float]] = [None] * len(ref)
    matched = 0
    matcher = SequenceMatcher(None, ref_tokens, pred_tokens, autojunk=False)
    for block in matcher.get_matching_blocks():
        for offset in range(block.size):
            starts[block.a + offset] = float(predicted[block.b + offset][1])
            matched += 1
    previous = 0.0
    for index, start in enumerate(starts):
        if start is None:
            starts[index] = previous
        else:
            previous = start
    return starts, matched


@dataclass
class SongScore:
    song: Song
    status: str
    words: int = 0
    matched: int = 0
    errors: list[float] = field(default_factory=list)  # absolute, seconds
    signed: list[float] = field(default_factory=list)  # predicted - reference

    @property
    def timed(self) -> bool:
        return self.status == "timed"

    @property
    def aae(self) -> float:
        return statistics.fmean(self.errors)

    @property
    def pco(self) -> float:
        return 100 * sum(e <= ON_TIME_SECONDS for e in self.errors) / len(self.errors)

    @property
    def within_karaoke(self) -> float:
        return 100 * sum(e <= KARAOKE_SECONDS for e in self.errors) / len(self.errors)


def score_song(condition: str, song: Song) -> Optional[SongScore]:
    run = read_json(run_path(condition, song))
    if run is None:
        return None
    score = SongScore(song=song, status=run["status"])
    if not score.timed:
        return score
    ref = reference_words(song)
    starts, score.matched = match_starts(ref, run["words"])
    score.words = len(ref)
    for word, start in zip(ref, starts):
        assert start is not None
        score.signed.append(start - word.start)
        score.errors.append(abs(start - word.start))
    return score


@dataclass
class Summary:
    condition: str
    songs: int
    timed: int
    aae_song: Optional[float]
    pco_song: Optional[float]
    pco_all_songs: Optional[float]
    aae_pooled: Optional[float]
    pco_pooled: Optional[float]
    median_error: Optional[float]
    within_1s: Optional[float]
    by_language: dict[str, dict[str, Any]]


def summarize(condition: str, scores: list[SongScore]) -> Summary:
    timed = [s for s in scores if s.timed]
    errors = [e for s in timed for e in s.errors]
    by_language: dict[str, dict[str, Any]] = {}
    for language in ("en", "es", "de", "fr"):
        group = [s for s in scores if s.song.language == language]
        group_timed = [s for s in group if s.timed]
        by_language[language] = {
            "songs": len(group),
            "timed": len(group_timed),
            "aae": (
                statistics.fmean(s.aae for s in group_timed) if group_timed else None
            ),
            "pco": (
                statistics.fmean(s.pco for s in group_timed) if group_timed else None
            ),
        }
    return Summary(
        condition=condition,
        songs=len(scores),
        timed=len(timed),
        aae_song=statistics.fmean(s.aae for s in timed) if timed else None,
        pco_song=statistics.fmean(s.pco for s in timed) if timed else None,
        pco_all_songs=(
            sum(s.pco for s in timed) / len(scores) if scores else None
        ),
        aae_pooled=statistics.fmean(errors) if errors else None,
        pco_pooled=(
            100 * sum(e <= ON_TIME_SECONDS for e in errors) / len(errors)
            if errors
            else None
        ),
        median_error=statistics.median(errors) if errors else None,
        within_1s=(
            100 * sum(e <= KARAOKE_SECONDS for e in errors) / len(errors)
            if errors
            else None
        ),
        by_language=by_language,
    )


def fmt(value: Optional[float], digits: int = 2) -> str:
    return "–" if value is None else f"{value:.{digits}f}"


def report(summaries: list[Summary], scores: dict[str, list[SongScore]]) -> str:
    total = len(load_songs())
    out = [
        "# JamendoLyrics MultiLang: the app's lyrics timing",
        "",
        f"{total} songs (English, Spanish, German, French) with hand-marked word "
        "start times. Each condition is given the audio and the lyrics text and "
        "puts a start time on every word. Errors are against the hand-marked starts.",
        "",
        "- **AAE**: average absolute word-start error, seconds (lower is better)",
        f"- **PCO**: % of words starting within {ON_TIME_SECONDS} s (higher is better)",
        "- **Per song**: each song's mean, then the mean over songs. **Pooled**: "
        "every word counts once.",
        f"- **Within {KARAOKE_SECONDS:g} s**: % of words lit within a second, the "
        "app's own on-time test",
        "- **Timed**: songs the app would time at all. The rest are left out of "
        "AAE and PCO; *PCO, all songs* counts them as 0%.",
        "",
        "## Conditions",
        "",
        "| Condition | What changes | Timed | AAE per song | PCO per song "
        "| PCO, all songs | AAE pooled | PCO pooled | Median error | Within 1 s |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for s in summaries:
        out.append(
            f"| `{s.condition}` | {CONDITIONS[s.condition].description} "
            f"| {s.timed}/{s.songs} | {fmt(s.aae_song)} | {fmt(s.pco_song, 0)} "
            f"| {fmt(s.pco_all_songs, 0)} | {fmt(s.aae_pooled)} "
            f"| {fmt(s.pco_pooled, 0)} | {fmt(s.median_error)} "
            f"| {fmt(s.within_1s, 0)} |"
        )
    out += [
        "",
        "## Published results on the same 79 songs",
        "",
        f"Table 3 of Durand, Stoller & Ewert, ICASSP 2023 ({PUBLISHED_SOURCE}). "
        "These systems are trained for this task; the app chains general-purpose "
        "models (source separation, Whisper, wav2vec2).",
        "",
        "| System | AAE | PCO |",
        "|---|---|---|",
        *[f"| {name} | {aae:.2f} | {pco} |" for name, aae, pco in PUBLISHED],
        "",
        "## By language (per song)",
        "",
        "| Condition | " + " | ".join(
            f"{lang} AAE | {lang} PCO" for lang in ("en", "es", "de", "fr")
        ) + " |",
        "|---|" + "---|" * 8,
    ]
    for s in summaries:
        cells = []
        for lang in ("en", "es", "de", "fr"):
            group = s.by_language[lang]
            cells += [fmt(group["aae"]), fmt(group["pco"], 0)]
        out.append(f"| `{s.condition}` | " + " | ".join(cells) + " |")

    app = scores.get("app")
    if app:
        out += ["", "## The app, song by song (worst first)", ""]
        out += [
            "| Song | Lang | AAE | PCO | Median signed | Flags |",
            "|---|---|---|---|---|---|",
        ]
        timed = sorted((s for s in app if s.timed), key=lambda s: -s.aae)
        for s in timed:
            flags = ", ".join(
                name
                for name, on in (
                    ("overlap", s.song.overlap),
                    ("polyphonic", s.song.polyphonic),
                    ("non-lexical", s.song.non_lexical),
                )
                if on
            )
            out.append(
                f"| {s.song.artist} – {s.song.title} | {s.song.language} "
                f"| {s.aae:.2f} | {s.pco:.0f} | {statistics.median(s.signed):+.2f} "
                f"| {flags} |"
            )
        untimed = [s for s in app if not s.timed]
        if untimed:
            out += ["", "Not timed: " + "; ".join(
                f"{s.song.artist} – {s.song.title} ({s.status})" for s in untimed
            )]
    return "\n".join(out) + "\n"


def main() -> int:
    songs = load_songs()
    summaries: list[Summary] = []
    scores: dict[str, list[SongScore]] = {}
    rows: list[dict[str, Any]] = []
    for condition in CONDITIONS:
        condition_scores = [
            s for s in (score_song(condition, song) for song in songs) if s
        ]
        if not condition_scores:
            continue
        if len(condition_scores) < len(songs):
            print(
                f"{condition}: {len(condition_scores)}/{len(songs)} songs run",
                file=sys.stderr,
            )
        scores[condition] = condition_scores
        summaries.append(summarize(condition, condition_scores))
        for s in condition_scores:
            rows.append(
                {
                    "condition": condition,
                    "song_id": s.song.song_id,
                    "language": s.song.language,
                    "status": s.status,
                    "words": s.words,
                    "matched": s.matched,
                    "aae": round(s.aae, 3) if s.timed else "",
                    "pco": round(s.pco, 1) if s.timed else "",
                    "within_1s": round(s.within_karaoke, 1) if s.timed else "",
                    "median_signed": (
                        round(statistics.median(s.signed), 3) if s.timed else ""
                    ),
                }
            )
    if not summaries:
        raise SystemExit("No runs yet; run run.py first")
    (RESULTS_DIR / "report.md").write_text(report(summaries, scores))
    (RESULTS_DIR / "summary.json").write_text(
        json.dumps([s.__dict__ for s in summaries], indent=1)
    )
    with (RESULTS_DIR / "per_song.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    for s in summaries:
        print(
            f"{s.condition:16} timed {s.timed}/{s.songs}  "
            f"AAE {fmt(s.aae_song)} s  PCO {fmt(s.pco_song, 1)}%  "
            f"(pooled {fmt(s.aae_pooled)} s / {fmt(s.pco_pooled, 1)}%)"
        )
    print(f"Report: {RESULTS_DIR / 'report.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

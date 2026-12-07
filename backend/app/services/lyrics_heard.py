"""
Checking a song's lyrics against what's sung: are the right words on screen at
the right time?

The alignment score can't say. It looks for each line's words only between
that line's timestamp and the next, and lyrics many seconds off still find
something to fit there ("Skyfall" scored 0.40 with 1% of its words on time).
So the vocals are transcribed without looking at the lyrics, and each clearly
heard word is looked for in the lyrics within a second of when it was sung.

A perfect song doesn't reach 100%: the transcriber mishears words too. The
share says how two copies of the lyrics compare on the same transcript.

Stored per song, so a later check doesn't transcribe again:

- `lyrics_heard` (JSON): {"version", "checked_at", "vocals": which vocals file
  was heard, "words": [[word, start, score], ...], "outcome", "now": the
  lyrics' numbers, "best": the numbers of the copy switched to}
- `lyrics_heard_version`: services/processing_versions.py LYRICS_HEARD_VERSION
- `lyrics_heard_lrc_md5`: md5 of the synced lyrics on screen after the check.
  When the lyrics change, "missing" checks the song again.

The per-song work is jobs/lyrics_heard_tasks.py.
"""

import json
import re
from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from statistics import median
from typing import Any, Iterable, Literal, Mapping, Optional, Sequence

from sqlalchemy.orm import Session

from app.db.models import DbSong
from app.services.lrc_offset_layer import lrc_md5
from app.services.lyrics_analysis import parse_lrc_lines, word_tokens
from app.services.lyrics_retiming import (
    CHUNK_SLACK_SECONDS,
    LEAD_IN_SECONDS,
    WORD_SECONDS,
    RetimingPlan,
    lyrics_text_lines,
)
from app.services.processing_versions import LYRICS_HEARD_VERSION, is_behind

# A heard word counts when the transcriber placed it at least this well.
MIN_WORD_SCORE = 0.4
# How far from when it's sung a word may be lit and still be on time.
ON_TIME_SECONDS = 1.0
# With fewer heard words than this the share says little.
MIN_HEARD_WORDS = 30

# Lyrics with at least this share on time are left alone without looking further.
# Set for the turbo model's transcripts: at 0.80, a third of lyrics missing a
# tenth of the song passed.
GOOD_SHARE = 0.85
# What another copy must gain to replace the lyrics on screen. Words timed from
# the transcript have a head start on this measure, so they must gain more.
MIN_GAIN = 0.10
MIN_GAIN_RECORDING = 0.15
# Below this, a copy isn't known to be this song.
MIN_SHARE = 0.4
# How much worse a copy may do on the other two measures (its own words that
# are sung, and the alignment score): this much, or this share of what it
# gains. Lyrics missing whole verses do well on both with the few lines they
# have, and a missing line is worse than one the transcriber didn't catch.
MAX_LOSS = 0.05
MAX_LOSS_OF_GAIN = 2 / 3
MIN_ALIGNMENT_SCORE = 0.3
# Between copies that do about as well, the line times a person wrote are
# preferred over moved ones, and those over times worked out from the recording.
HOW_COST = {"as_found": 0.0, "shifted": 0.01, "recording": 0.03}
PRIOR_WEIGHT = 0.05

# A whole-song shift smaller than this isn't worth trying here.
MIN_SHIFT_SECONDS = 0.5

# Oohs and yeahs: transcribers and lyrics sites write them differently.
_FILLER_RE = re.compile(r"^(o+h*|a+h*|y+e+a+h*|(na)+|(la)+|he+y+|m+h*m*|u+h+|wo+a*h*)$")

How = Literal["as_found", "shifted", "recording"]


def _plain(word: str) -> str:
    return re.sub(r"[\W_]+", "", word.lower())


def timed_words(words: Iterable[Mapping[str, Any]]) -> list[tuple[str, float]]:
    """(word, start) for comparing, without oohs and yeahs."""
    return [
        (text, float(word["start"]))
        for word in words
        if (text := _plain(str(word["word"]))) and not _FILLER_RE.match(text)
    ]


def clearly_heard(words: Iterable[Mapping[str, Any]]) -> list[tuple[str, float]]:
    return timed_words(w for w in words if (w.get("score") or 0.0) >= MIN_WORD_SCORE)


def on_time_share(
    words: Sequence[tuple[str, float]], other: Sequence[tuple[str, float]]
) -> float:
    """Share of `words` that `other` also has, within ON_TIME_SECONDS."""
    if not words:
        return 0.0
    starts: dict[str, list[float]] = defaultdict(list)
    for text, start in other:
        starts[text].append(start)
    for times in starts.values():
        times.sort()
    found = 0
    for text, start in words:
        times = starts.get(text, [])
        index = bisect_left(times, start - ON_TIME_SECONDS)
        found += index < len(times) and times[index] <= start + ON_TIME_SECONDS
    return found / len(words)


@dataclass
class Copy:
    """One way to show the song's lyrics, and how it compares with the singing."""

    source: str
    how: How
    lrc: str
    alignment: Mapping[str, Any]
    # Share of the heard words on screen on time, and of its words that are sung.
    heard: float = 0.0
    sung: float = 0.0
    prior: float = 0.5
    option_id: Optional[int] = None
    shift: Optional[float] = None
    # Filled in by measure().
    numbers: dict[str, Any] = field(default_factory=dict)

    @property
    def score(self) -> float:
        return float(self.alignment.get("mean_score") or 0.0)


def measure(copy: Copy, heard: Sequence[tuple[str, float]]) -> Copy:
    shown = timed_words(copy.alignment.get("words") or [])
    copy.heard = on_time_share(heard, shown)
    copy.sung = on_time_share(shown, heard)
    copy.numbers = {
        "source": copy.source,
        "how": copy.how,
        "heard": round(copy.heard, 3),
        "sung": round(copy.sung, 3),
        "score": round(copy.score, 3),
    }
    if copy.shift is not None:
        copy.numbers["shift"] = copy.shift
    return copy


def is_clearly_better(copy: Copy, now: Copy) -> bool:
    gain = copy.heard - now.heard
    loss = max(MAX_LOSS, MAX_LOSS_OF_GAIN * gain)
    return (
        copy.heard >= MIN_SHARE
        and gain >= (MIN_GAIN_RECORDING if copy.how == "recording" else MIN_GAIN)
        and copy.sung >= now.sung - loss
        and copy.score >= max(MIN_ALIGNMENT_SCORE, now.score - loss)
    )


def better_copies(now: Copy, copies: Iterable[Copy]) -> list[Copy]:
    """The copies clearly better than the lyrics on screen, best first."""

    def rank(copy: Copy) -> float:
        fit = (copy.heard + copy.sung) / 2
        return fit - HOW_COST[copy.how] + PRIOR_WEIGHT * copy.prior

    return sorted(
        (copy for copy in copies if is_clearly_better(copy, now)),
        key=rank,
        reverse=True,
    )


def _from_numbers(numbers: Mapping[str, Any]) -> Copy:
    return Copy(
        source=numbers["source"],
        how=numbers["how"],
        lrc="",
        alignment={"mean_score": numbers["score"]},
        heard=numbers["heard"],
        sung=numbers["sung"],
    )


def still_no_better(layer: Mapping[str, Any]) -> bool:
    """Whether an earlier check tried the copies there are and, by today's
    rule too, none was clearly better. Trying them again would change nothing."""
    if layer.get("outcome") != "no_better" or not layer.get("now"):
        return False
    now = _from_numbers(layer["now"])
    return not any(
        is_clearly_better(_from_numbers(numbers), now)
        for numbers in layer.get("tried") or []
    )


# --- another song's lyrics ------------------------------------------------


# Lyrics this much on time are this song's, whatever the transcript reads like.
WRONG_SONG_MAX_SHARE = 0.15
# Two different songs share about none of their three-word phrases (1.5% at
# most in 99 of 100 pairs of songs), and few of their longer words. Misheard
# lyrics share more of at least one.
WRONG_SONG_MAX_PHRASES = 0.012
WRONG_SONG_MAX_LONG_WORDS = 0.15
LONG_WORD_LETTERS = 5
# A transcript shorter or less sure than this can't say.
WRONG_SONG_MIN_PHRASES = 60
WRONG_SONG_MIN_WORD_SCORE = 0.6

# Japanese, Chinese and Korean letters.
_EAST_ASIAN_RE = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")


def _phrases(tokens: Sequence[str]) -> set[tuple[str, ...]]:
    return {tuple(tokens[i : i + 3]) for i in range(len(tokens) - 2)}


def _shared(a: set, b: set) -> float:
    return len(a & b) / max(1, min(len(a), len(b)))


def _tokens(texts: Iterable[str]) -> list[str]:
    return [t for text in texts for t in word_tokens(text) if not _FILLER_RE.match(t)]


def _mostly_east_asian(text: str) -> bool:
    letters = [char for char in text if char.isalpha()]
    return 2 * len(_EAST_ASIAN_RE.findall(text)) > len(letters) > 0


def is_another_song(
    content: str,
    kind: Literal["plain", "synced"],
    words: Sequence[Mapping[str, Any]],
) -> bool:
    """Whether a lyrics text clearly isn't what's sung in the transcript `words`.

    Compares words only, not times, so lyrics for this song that are badly out
    of sync aren't another song's.
    """
    lines = lyrics_text_lines(content, kind)
    sung = _tokens(str(w["word"]) for w in words)
    phrases = _phrases(sung)
    if not lines or len(phrases) < WRONG_SONG_MIN_PHRASES:
        return False
    if _mostly_east_asian(" ".join(lines)):
        return not _mostly_east_asian(" ".join(sung))
    scores = [float(w.get("score") or 0.0) for w in words]
    if sum(scores) / len(scores) < WRONG_SONG_MIN_WORD_SCORE:
        return False
    written = _tokens(lines)
    clear = _tokens(
        str(w["word"]) for w in words if (w.get("score") or 0.0) >= MIN_WORD_SCORE
    )
    return (
        _shared(_phrases(written), phrases) <= WRONG_SONG_MAX_PHRASES
        and _shared(
            {t for t in written if len(t) >= LONG_WORD_LETTERS},
            {t for t in clear if len(t) >= LONG_WORD_LETTERS},
        )
        <= WRONG_SONG_MAX_LONG_WORDS
    )


def heard_shift(lrc: str, plan: RetimingPlan) -> Optional[float]:
    """The whole-song shift that puts the lines where the transcript heard them.

    The middle of every clearly heard line's own difference, so a few lines
    matched to the wrong chorus don't move it. `plan` is plan_retiming's for
    this LRC's lines.
    """
    starts = [
        line["timestamp"]
        for line in parse_lrc_lines(lrc)
        if lyrics_text_lines(line["text"], "plain")
    ]
    if len(starts) != plan["line_count"]:
        return None
    # A first chunk starting at 0 holds lines before the first one heard.
    differences = [
        chunk["start"] + CHUNK_SLACK_SECONDS - starts[chunk["first_line"]]
        for chunk in plan["chunks"]
        if chunk["start"] > 0
    ]
    if not differences:
        return None
    shift = round(median(differences) - LEAD_IN_SECONDS, 1)
    return shift if abs(shift) >= MIN_SHIFT_SECONDS else None


# --- what's stored on the song ---------------------------------------------


def with_every_word(alignment: Mapping[str, Any], lrc: str) -> dict[str, Any]:
    """The alignment with a time for every word of `lrc`.

    The aligner can leave out a line it couldn't place, or cut a word in two
    ("nada.(Up"). Words stored with lyrics have to read as their text, so one
    such line would cost the whole copy. Those words go between their
    neighbours, not before their own line starts, with a score of 0.
    """
    text = [
        (line["timestamp"], index, word)
        for index, line in enumerate(parse_lrc_lines(lrc))
        for word in line["text"].split()
    ]
    aligned = list(alignment["words"])
    if [w["word"] for w in aligned] == [word for _, _, word in text]:
        return dict(alignment)
    matcher = SequenceMatcher(
        None, [w["word"] for w in aligned], [t[2] for t in text], autojunk=False
    )
    words: list[dict[str, Any]] = []
    for tag, a_from, a_to, t_from, t_to in matcher.get_opcodes():
        if tag == "equal":
            words += [
                {**word, "line_index": text[t_from + i][1]}
                for i, word in enumerate(aligned[a_from:a_to])
            ]
            continue
        missing = text[t_from:t_to]
        after = aligned[a_to]["start"] if a_to < len(aligned) else None
        for i, (line_start, index, word) in enumerate(missing):
            start = max(words[-1]["end"] if words else 0.0, line_start)
            room = WORD_SECONDS
            if after is not None:
                start = min(start, after)
                room = min(room, (after - start) / (len(missing) - i))
            words.append(
                {
                    "word": word,
                    "start": round(start, 3),
                    "end": round(start + room, 3),
                    "score": 0.0,
                    "line_index": index,
                }
            )
    return {**alignment, "words": words, "word_count": len(words)}


def vocals_key(vocals_path: Path) -> str:
    """Changes when the vocals file is replaced, so it's transcribed again."""
    stat = vocals_path.stat()
    return f"{stat.st_size}:{int(stat.st_mtime)}"


def read_layer(song: DbSong) -> dict[str, Any]:
    try:
        layer = json.loads(str(song.lyrics_heard or "{}"))
    except ValueError:
        return {}
    return layer if isinstance(layer, dict) else {}


def stored_words(layer: Mapping[str, Any], key: str) -> Optional[list[dict[str, Any]]]:
    """The transcript's words from an earlier check of the same vocals file."""
    if layer.get("vocals") != key or not isinstance(layer.get("words"), list):
        return None
    return [
        {"word": word, "start": start, "score": score}
        for word, start, score in layer["words"]
    ]


def is_current(synced_lyrics: Optional[str], version, checked_md5) -> bool:
    """Whether the lyrics on screen are the ones last checked, by this version."""
    return (
        not is_behind(version, LYRICS_HEARD_VERSION)
        and checked_md5 is not None
        and checked_md5 == lrc_md5(synced_lyrics)
    )


def _selection(session: Session) -> dict[str, list[str]]:
    from app.services.file_service import FileService

    files = FileService()
    covered, missing = [], []
    rows = (
        session.query(
            DbSong.id,
            DbSong.synced_lyrics,
            DbSong.lyrics_heard_version,
            DbSong.lyrics_heard_lrc_md5,
        )
        .filter(
            DbSong.synced_lyrics.isnot(None),
            DbSong.synced_lyrics != "",
            DbSong.lyrics_hand_picked_at.is_(None),
            DbSong.lyrics_from_transcript.isnot(True),
        )
        .order_by(DbSong.id)
    )
    for song_id, synced, version, checked_md5 in rows:
        if not files.get_vocals_path(song_id, ".mp3").exists():
            continue
        covered.append(song_id)
        if not is_current(synced, version, checked_md5):
            missing.append(song_id)
    return {"all": covered, "missing": missing}


def select_ids(session: Session, mode: str) -> list[str]:
    """ "all": every song whose synced lyrics came from a search. "missing": the
    ones never checked, or whose lyrics changed since."""
    return _selection(session)[mode]


def summary(session: Session) -> dict:
    selection = _selection(session)
    covered = len(selection["all"])
    return {
        "coverage": {"have": covered - len(selection["missing"]), "of": covered},
        "modeCounts": {mode: len(ids) for mode, ids in selection.items()},
    }

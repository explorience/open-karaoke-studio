"""
Filling in the lines a lyrics page leaves out.

A web page usually has the right words but writes a repeated part once. The AI
transcript hears every repeat but gets words wrong. Together they give every
line that's sung, with the right words:

1. Where the transcript heard words, they're split into runs that each sound
   like one of the page's lines ("take a loan" is "tag along"). Any line can
   come back, or never be sung.
2. Where someone sings and no line was placed, the page line the audio itself
   fits is used, if one fits well.
3. A page line still without a place goes between its neighbours, when someone
   sings there.
4. Singing that's left gets the transcript's own words, as a guess, if the
   audio backs them up.

The limits were set by ear on nine songs and checked on 24 others. English
only: what sounds alike is worked out from spelling.

No GPU or database here: `letters` comes from lyrics_alignment.hear_letters.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal, Mapping, Optional, Sequence

import numba
import numpy as np
from rapidfuzz import fuzz
from rapidfuzz.distance import LCSseq

from app.services.lyrics_alignment import FRAMES_PER_SECOND, LetterScores
from app.services.lyrics_line_split import split_words_into_lines
from app.services.lyrics_retiming import (
    LEAD_IN_SECONDS,
    MIN_LINE_GAP_SECONDS,
    format_timestamp,
    is_section_header,
)
from app.services.singing_map import Interval, intersect, subtract, union

# --- 1. The transcript. A run of words scores (how well it matches a line -
# ENOUGH_ALIKE) x the line's length, less the cost of getting to that line.
ENOUGH_ALIKE = 0.64
SOUND_WEIGHT = 0.7  # the rest is the line's letters heard in the audio
SKIP_COST = 0.5  # skipping a line or two, or on to a later section
REPEAT_COST = 0.7  # the same line again, or back to a section's first line
JUMP_COST = 1.4  # anywhere else on the page
MAX_WORD_GAP_SECONDS = 7.0  # between two words of one line
MAX_RUN_WORDS = 30
# A repeat whose letters the audio has less of than this was made up by the transcriber.
MIN_REPEAT_FIT = 0.2
MIN_LINE_SECONDS = 0.2

# --- 2. The audio alone, in log-probabilities.
LETTER_FLOOR = -7.0  # one misheard letter can't cost more than this
UNEXPLAINED_COST = 2.2  # a heard letter that no line explains
STRETCH_COST = 0.02  # per quiet frame in a line, so it doesn't span a break
AUDIO_NEXT_COST, AUDIO_REPEAT_COST, AUDIO_JUMP_COST = 3.0, 4.0, 5.0
MIN_AUDIO_FIT = 0.6
MIN_AUDIO_LETTERS = 8
MIN_GAP_SECONDS = 1.2

# --- 3. Singing there must be, per line put between its neighbours.
SECONDS_PER_PLACED_LINE = 0.8

# --- 4. Guitar heard as words fits the audio 0-0.25, singing 0.3 or more.
MIN_GUESS_FIT = 0.27
MIN_GUESS_WORDS = 3

# A word's end can be held far too long; a line is over this long after its last word starts.
MAX_LAST_WORD_SECONDS = 4.0

LineKind = Literal["page", "repeat", "guess"]


@dataclass
class SungLine:
    text: str
    start: float
    end: float
    kind: LineKind = "page"
    page_line: Optional[int] = None
    heard: str = ""  # the transcript's words there
    fit: float = 0.0  # how alike the line and the letters heard there are
    words: range = field(default_factory=lambda: range(0))


@dataclass
class FilledLyrics:
    lines: list[SungLine]
    # Share of the transcript's words that one of the page's lines accounts for.
    covered_share: float
    # Page lines that found no place in the song.
    lost: list[str]

    def count(self, kind: LineKind) -> int:
        return sum(line.kind == kind for line in self.lines)

    @property
    def guesses(self) -> list[str]:
        return [line.text for line in self.lines if line.kind == "guess"]

    @property
    def lrc(self) -> str:
        stamped, earliest = [], 0.0
        for line in self.lines:
            start = max(line.start - LEAD_IN_SECONDS, earliest)
            stamped.append(f"{format_timestamp(start)}{line.text}")
            earliest = start + MIN_LINE_GAP_SECONDS
        return "\n".join(stamped)


# --- text -------------------------------------------------------------------


def page_lines(text: str) -> tuple[list[str], list[bool]]:
    """The page's lines, and whether each is the first of its section."""
    lines: list[str] = []
    starts: list[bool] = []
    new_section = True
    for raw in text.splitlines():
        # "[?]": a word the page's writer couldn't make out.
        line = re.sub(r"\s+", " ", raw.replace("[?]", " ")).strip()
        if (
            not re.search(r"\w", line)
            or is_section_header(line)
            or line == "You might also like"  # Genius puts it between sections
        ):
            new_section = True
            continue
        lines.append(line)
        starts.append(new_section)
        new_section = False
    return lines, starts


def _spell(text: str) -> str:
    """The text as the alignment model spells it: a-z and ', words joined by |."""
    return "|".join(re.findall(r"[a-z']*[a-z][a-z']*", text.lower().replace("’", "'")))


def _letters_only(text: str) -> str:
    return _spell(text).replace("|", "")


_SOUNDS = (
    (r"ph", "f"),
    (r"gh", ""),
    (r"wh", "w"),
    (r"kn", "n"),
    (r"wr", "r"),
    (r"[sc]h|tch", "S"),
    (r"th", "t"),
    (r"[cqgkx]+", "k"),
    (r"[dt]+", "t"),
    (r"[bp]+", "p"),
    (r"[fv]+", "f"),
    (r"[szj]+", "s"),
    (r"m|n", "n"),
    (r"[aeiouyhw' ]+", "a"),
)


def sound(text: str) -> str:
    """Letters that sound alike become the same: "tag along" is nearly "take a loan"."""
    text = re.sub(r"[^a-z' ]", "", text.lower().replace("’", "'"))
    text = re.sub(r"e\b", "", text)
    for pattern, new in _SOUNDS:
        text = re.sub(pattern, new, text)
    return re.sub(r"(.)\1+", r"\1", text)


class _Heard:
    """The letters the alignment model hears, the likeliest one per frame."""

    def __init__(self, letters: LetterScores) -> None:
        self._at: list[float] = []
        text: list[str] = []
        previous = -1
        for frame, label in enumerate(letters.scores.argmax(1)):
            if label != previous and label != letters.blank:
                if letters.labels[label] != "|":
                    self._at.append(frame / FRAMES_PER_SECOND)
                    text.append(letters.labels[label])
            previous = label
        self._text = "".join(text)

    def between(self, start: float, end: float) -> str:
        first, last = np.searchsorted(self._at, [start - 0.1, end + 0.1])
        return self._text[first:last]

    def fit(self, text: str, start: float, end: float) -> float:
        return fuzz.ratio(_letters_only(text), self.between(start, end)) / 100


def _run_end(run: Sequence[Mapping[str, Any]]) -> float:
    return min(run[-1]["end"], run[-1]["start"] + MAX_LAST_WORD_SECONDS)


# --- 1. the transcript --------------------------------------------------------


def _match_transcript(
    lines: Sequence[str],
    starts: Sequence[bool],
    words: Sequence[Mapping[str, Any]],
    heard: _Heard,
) -> list[SungLine]:
    """Split the transcript into runs of words, each sung as one page line or none."""
    n, count = len(lines), len(words)
    sounds = [sound(line) for line in lines]
    sizes = [len(line.split()) for line in lines]
    spelled = [_letters_only(line) for line in lines]
    # A line without letters ("1-6-1-2") can't be matched by sound.
    usable = [i for i in range(n) if sounds[i] and spelled[i]]

    # move[p, i]: the cost of singing line i after line p; p = n is the song's start.
    move = np.full((n + 1, n), JUMP_COST)
    for i in range(n):
        if starts[i]:
            move[:, i] = REPEAT_COST
            move[:i, i] = SKIP_COST
        move[max(0, i - 3) : i, i] = SKIP_COST
        move[i, i] = REPEAT_COST
        if i:
            move[i - 1, i] = 0.0
    move[n, 0] = 0.0

    # best[j, p]: the best score for the first j words with p the last line sung.
    best = np.full((count + 1, n + 1), -1e9)
    best[0, n] = 0.0
    # (j, line) -> (first word, line before, score) of the run ending at word j.
    runs: dict[tuple[int, int], tuple[int, int, float]] = {}
    for j in range(1, count + 1):
        best[j] = best[j - 1]
        for i in range(j - 1, max(-1, j - MAX_RUN_WORDS), -1):
            if (
                i + 1 < j
                and words[i + 1]["start"] - words[i]["start"] > MAX_WORD_GAP_SECONDS
            ):
                break
            said = sound(" ".join(str(w["word"]) for w in words[i:j]))
            if not said:
                continue
            next_start = words[j]["start"] if j < count else words[j - 1]["end"]
            audio = heard.between(
                words[i]["start"], min(next_start, words[j - 1]["end"] + 0.3) - 0.1
            )
            for line in usable:
                if not 0.4 * sizes[line] <= j - i <= 1.7 * sizes[line] + 2:
                    continue
                alike = fuzz.ratio(sounds[line], said) / 100
                if alike < 0.55:
                    continue
                in_audio = LCSseq.similarity(spelled[line], audio) / len(spelled[line])
                value = (
                    SOUND_WEIGHT * alike + (1 - SOUND_WEIGHT) * in_audio - ENOUGH_ALIKE
                )
                if value <= 0:
                    continue
                reach = best[i] - move[:, line]
                before = int(np.argmax(reach))
                total = float(reach[before]) + value * len(sounds[line])
                if total > best[j, line]:
                    best[j, line] = total
                    runs[(j, line)] = (i, before, total)

    sung: list[SungLine] = []
    j, line = count, int(np.argmax(best[count]))
    while line < n and j > 0:
        run = runs.get((j, line))
        if run is None or run[2] != best[j, line]:
            j -= 1
            continue
        i, before, _ = run
        start, end = words[i]["start"], _run_end(words[i:j])
        sung.append(
            SungLine(
                lines[line],
                start,
                end,
                page_line=line,
                heard=" ".join(str(w["word"]) for w in words[i:j]),
                fit=heard.fit(lines[line], start, end),
                words=range(i, j),
            )
        )
        j, line = i, before
    return sung[::-1]


# --- 2. the audio alone -------------------------------------------------------


@numba.njit
def _best_path(scores, unexplained, tokens, first, last, move):  # pragma: no cover
    """Viterbi over the page's lines. Per frame and line: did the line end there,
    when did it begin, and which line came before.

    `scores` is frames x labels, 0 for the likeliest label. A line's states
    alternate letter, pause, letter. quiet[i] is "line i was the last one sung".
    """
    frames, n, total = scores.shape[0], len(first), len(tokens)
    state = np.full(total, -1e9)
    begun = np.zeros(total, np.int32)
    came = np.zeros(total, np.int32)
    quiet = np.full(n + 1, -1e9)
    quiet[n] = 0.0
    ended = np.zeros((frames, n), np.bool_)
    begun_at = np.zeros((frames, n), np.int32)
    came_from = np.zeros((frames, n), np.int32)
    for t in range(frames):
        old = quiet.copy()
        for i in range(n):
            # Backwards, so state[s - 1] and state[s - 2] are still last frame's.
            for s in range(last[i], first[i] - 1, -1):
                best, b, c = state[s], begun[s], came[s]
                if s > first[i] and state[s - 1] > best:
                    best, b, c = state[s - 1], begun[s - 1], came[s - 1]
                letter = (s - first[i]) % 2 == 0
                if (
                    letter
                    and s - 2 >= first[i]
                    and tokens[s] != tokens[s - 2]
                    and state[s - 2] > best
                ):
                    best, b, c = state[s - 2], begun[s - 2], came[s - 2]
                if s == first[i]:
                    for p in range(n + 1):
                        value = old[p] - move[p, i]
                        if value > best:
                            best, b, c = value, t, p
                state[s] = best + scores[t, tokens[s]]
                if not letter:
                    state[s] -= STRETCH_COST
                begun[s], came[s] = b, c
        for i in range(n + 1):
            quiet[i] = old[i] + unexplained[t]
        for i in range(n):
            if state[last[i]] > quiet[i]:
                quiet[i] = state[last[i]]
                ended[t, i] = True
                begun_at[t, i], came_from[t, i] = begun[last[i]], came[last[i]]
    return quiet, ended, begun_at, came_from


def _match_audio(
    letters: LetterScores,
    lines: Sequence[str],
    starts: Sequence[bool],
    stretch: Interval,
) -> list[SungLine]:
    """The page lines that best explain a stretch of audio."""
    index = {label: i for i, label in enumerate(letters.labels)}
    spelled = {i: _spell(line) for i, line in enumerate(lines)}
    usable = [i for i, text in spelled.items() if text]
    offset = int(max(0.0, stretch[0] - 0.1) * FRAMES_PER_SECOND)
    part = letters.scores[offset : int(stretch[1] * FRAMES_PER_SECOND) + 5]
    if not usable or not len(part):
        return []
    scores = np.maximum(part - part.max(1, keepdims=True), LETTER_FLOOR).astype(
        np.float64
    )
    unexplained = np.maximum(scores[:, letters.blank], -UNEXPLAINED_COST)

    tokens: list[int] = []
    first, last = [], []
    for i in usable:
        first.append(len(tokens))
        for letter in spelled[i]:
            tokens += [index[letter], letters.blank]
        tokens.pop()
        last.append(len(tokens) - 1)
    n = len(usable)
    move = np.full((n + 1, n), AUDIO_JUMP_COST)
    for k, i in enumerate(usable):
        if starts[i]:
            move[:, k] = AUDIO_REPEAT_COST
        move[k, k] = AUDIO_REPEAT_COST
        if k:
            move[k - 1, k] = AUDIO_NEXT_COST
    move[n] = AUDIO_REPEAT_COST
    quiet, ended, begun_at, came_from = _best_path(
        scores, unexplained, np.array(tokens), np.array(first), np.array(last), move
    )

    sung: list[SungLine] = []
    k, t = int(np.argmax(quiet)), len(scores) - 1
    while t >= 0 and k < n:
        if not ended[t, k]:
            t -= 1
            continue
        begin, before = int(begun_at[t, k]), int(came_from[t, k])
        sung.append(
            SungLine(
                lines[usable[k]],
                (offset + begin) / FRAMES_PER_SECOND,
                (offset + t + 1) / FRAMES_PER_SECOND,
                page_line=usable[k],
            )
        )
        t, k = begin - 1, before
    return sung[::-1]


# --- tidying up ---------------------------------------------------------------


def _mark_repeats(sung: Sequence[SungLine]) -> None:
    """The longest way to read the page once, top to bottom, is "page"; the rest repeats."""
    length: list[int] = []
    previous: list[int] = []
    for k, line in enumerate(sung):
        before = [j for j in range(k) if sung[j].page_line < line.page_line]  # type: ignore[operator]
        best = max(before, key=lambda j: length[j], default=-1)
        length.append(1 + (length[best] if best >= 0 else 0))
        previous.append(best)
        line.kind = "repeat"
    k = int(np.argmax(length)) if length else -1
    while k >= 0:
        sung[k].kind = "page"
        k = previous[k]


def _ending_unsung(line: SungLine, heard: _Heard) -> bool:
    """Neither the transcript nor the audio has the line's last word."""
    short = line.text.rsplit(" ", 1)[0]
    if len(short.split()) < 3:
        return False
    if heard.fit(short, line.start, line.end) <= heard.fit(
        line.text, line.start, line.end
    ):
        return False
    said = sound(line.heard)
    return not said or fuzz.ratio(sound(short), said) > fuzz.ratio(
        sound(line.text), said
    )


def _drop_unsung_endings(sung: Sequence[SungLine], heard: _Heard) -> None:
    """Leave off a last word that's missing most times the line is sung.

    Once proves nothing (the last word is often the hardest to hear), and a
    missing word is worse than an extra one.
    """
    for text in {line.text for line in sung}:
        same = [line for line in sung if line.text == text]
        unsung = [line for line in same if _ending_unsung(line, heard)]
        if len(unsung) >= 3 and len(unsung) > len(same) / 2:
            for line in unsung:
                line.text = text.rsplit(" ", 1)[0]


def _place_between_neighbours(
    lines: Sequence[str], sung: Sequence[SungLine], voice: list[Interval]
) -> list[SungLine]:
    """Page lines sung nowhere, put between their neighbours when someone sings there."""
    used = {line.page_line for line in sung}
    placed: list[SungLine] = []
    for before, after in zip(sung, sung[1:]):
        assert before.page_line is not None and after.page_line is not None
        missing = range(before.page_line + 1, after.page_line)
        if not missing or any(i in used for i in missing):
            continue
        gap = intersect([(before.end, after.start)], voice)
        singing = sum(b - a for a, b in gap)
        if singing < SECONDS_PER_PLACED_LINE * len(missing):
            continue
        used |= set(missing)
        # Each gets the same amount of singing; word alignment does the rest.
        share = singing / len(missing)
        for k, i in enumerate(missing):
            start, end = _sung_time(gap, k * share), _sung_time(gap, (k + 1) * share)
            placed.append(SungLine(lines[i], start, end, page_line=i))
    return placed


def _sung_time(gap: Sequence[Interval], singing: float) -> float:
    """The moment `singing` seconds into the singing in `gap`."""
    for start, end in gap:
        if singing < end - start:
            return start + singing
        singing -= end - start
    return gap[-1][1]


def _guesses(
    words: Sequence[Mapping[str, Any]], matched: set[int], heard: _Heard
) -> list[SungLine]:
    """The transcript's own words where no line is, cut into readable lines."""
    runs: list[list[Mapping[str, Any]]] = []
    previous = -2
    for k, word in enumerate(words):
        if k in matched:
            continue
        if k == previous + 1 and word["start"] - words[previous]["end"] < 1.0:
            runs[-1].append(word)
        else:
            runs.append([word])
        previous = k
    found = []
    for run in runs:
        text = " ".join(str(w["word"]) for w in run)
        if (
            len(run) < MIN_GUESS_WORDS
            or heard.fit(text, run[0]["start"], _run_end(run)) < MIN_GUESS_FIT
        ):
            continue
        for part in split_words_into_lines(run):
            text = " ".join(str(w["word"]) for w in part)
            found.append(
                SungLine(
                    text[:1].upper() + text[1:],
                    part[0]["start"],
                    _run_end(part),
                    kind="guess",
                )
            )
    return found


def fill_lyrics(
    text: str,
    transcript_words: Sequence[Mapping[str, Any]],
    letters: LetterScores,
    singing_map: Mapping[str, Any],
) -> Optional[FilledLyrics]:
    """Every line that's sung, in order, from a lyrics page and the transcript.

    None when no line of the page is heard.
    """
    lines, starts = page_lines(text)
    voice = union(
        [(a, b) for a, b in singing_map["lead"]],
        [(a, b) for a, b in singing_map.get("backing") or []],
    )
    # The transcriber's made-up words ("Thank you" over a solo) sit where nobody sings.
    words = [
        w
        for w in transcript_words
        if _spell(str(w["word"]))
        and intersect([(w["start"] - 0.2, w["start"] + 0.6)], voice)
    ]
    if not lines or not words:
        return None
    heard = _Heard(letters)

    sung = _match_transcript(lines, starts, words, heard)
    _mark_repeats(sung)
    sung = [
        line
        for line in sung
        if line.kind == "page"
        or (line.fit >= MIN_REPEAT_FIT and line.end - line.start >= MIN_LINE_SECONDS)
    ]
    for stretch in subtract(voice, union([(line.start, line.end) for line in sung])):
        if stretch[1] - stretch[0] < MIN_GAP_SECONDS:
            continue
        for line in _match_audio(letters, lines, starts, stretch):
            line.fit = heard.fit(line.text, line.start, line.end)
            if line.fit >= MIN_AUDIO_FIT and len(_spell(line.text)) >= (
                MIN_AUDIO_LETTERS
            ):
                sung.append(line)
    if not sung:
        return None
    sung.sort(key=lambda line: line.start)
    _mark_repeats(sung)
    _drop_unsung_endings(sung, heard)
    sung += _place_between_neighbours(lines, sung, voice)
    sung.sort(key=lambda line: line.start)

    shown = [(line.start, line.end) for line in sung]
    matched = {k for line in sung for k in line.words}
    matched |= {
        k
        for k, w in enumerate(words)
        if any(a - 0.1 <= w["start"] < b for a, b in shown)
    }
    guesses = _guesses(words, matched, heard)
    used = {line.page_line for line in sung}
    return FilledLyrics(
        lines=sorted(sung + guesses, key=lambda line: line.start),
        covered_share=round(len(matched) / len(words), 3),
        lost=[line for i, line in enumerate(lines) if i not in used],
    )

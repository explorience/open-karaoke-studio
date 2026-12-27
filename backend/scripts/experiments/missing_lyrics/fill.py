"""Step 2: which of the song's own lines is sung at each moment.

1. Where the transcript heard words: split them into runs that each sound like one
   of the page's lines. Any line can come back, or never be sung.
2. Where someone sings but the transcript has nothing: find the page line the audio
   itself fits (listen.py's frames). Has to fit well.
3. What's left: the AI's own words if the audio backs them up, else blank.

From backend/: PYTHONPATH=. venv/bin/python scripts/experiments/missing_lyrics/fill.py [-v]
Writes results/filled.json.
"""

import json
import re
import sys
from pathlib import Path
from typing import Any

import numba
import numpy as np
from rapidfuzz import fuzz
from rapidfuzz.distance import LCSseq

from app.services.singing_map import intersect, subtract, union

HERE = Path(__file__).parent
SONGS = HERE.parents[2] / "reports/missing_lyrics/songs.json"
FPS = 50.0

# Step 1. A run of words scores (how well it matches - ENOUGH) x the line's length.
ENOUGH = 0.64
SOUND_WEIGHT = 0.7  # the rest is the letters heard in the audio
REPEAT_COST = 0.7  # the same line again, or a section's first line
SKIP_COST = 0.5  # skipping a line or two, or on to a later section
JUMP_COST = 1.4  # anywhere else on the page
MAX_WORD_GAP = 7.0  # seconds between two words of one line

# Step 2, on the audio alone.
FLOOR = -7.0  # one misheard letter can't cost more than this
FILLER = 2.2  # cost of a heard letter that no lyric line explains
STRETCH = 0.02  # per quiet frame inside a line, so a line doesn't span a break
START, REPEAT, JUMP = 3.0, 1.0, 2.0
MIN_FIT = 0.6  # how alike the line and the letters heard are
MIN_LETTERS = 8
MIN_GAP_SECONDS = 1.2

# Step 3.
MIN_GUESS_FIT = (
    0.27  # by ear, 2026-12-06: guitar heard as words 0-0.25, singing from 0.3
)
MIN_GUESS_WORDS = 3
MIN_BLANK_SECONDS = 2.0


def page_lines(text: str) -> tuple[list[str], list[bool]]:
    lines, starts, new = [], [], True
    for raw in text.splitlines():
        line = raw.replace("[?]", " ").strip()
        if re.fullmatch(r"\[.*\]", line) or line == "You might also like":
            line = ""
        if not re.search(r"\w", line):
            new = True
            continue
        if not letters(line).replace(
            "'", ""
        ):  # only digits ("1-6-1-2") or another alphabet
            continue
        lines.append(re.sub(r"\s+", " ", line))
        starts.append(new)
        new = False
    return lines, starts


def letters(text: str) -> str:
    text = text.lower().replace("’", "'").replace("е", "e")
    return "|".join(re.findall(r"[a-z']+", text))


SOUNDS = [
    (r"ph", "f"), (r"gh|wh|kn|wr", lambda m: {"gh": "", "wh": "w", "kn": "n", "wr": "r"}[m[0]]),
    (r"[sc]h|tch", "S"), (r"th", "t"), (r"[cqgkx]+", "k"), (r"[dt]+", "t"), (r"[bp]+", "p"),
    (r"[fv]+", "f"), (r"[szj]+", "s"), (r"m|n", "n"), (r"[aeiouyhw' ]+", "a"),
]  # fmt: skip


def sound(text: str) -> str:
    """Letters that sound alike become the same: "tag along" ≈ "take a loan"."""
    text = re.sub(r"[^a-z' ]", "", text.lower().replace("’", "'"))
    text = re.sub(r"e\b", "", text)
    for pattern, new in SOUNDS:
        text = re.sub(pattern, new, text)
    return re.sub(r"(.)\1+", r"\1", text)


class Heard:
    """The letters the alignment model hears, most likely one per frame."""

    def __init__(self, logp: np.ndarray, labels: list[str]) -> None:
        self.at, text, previous = [], [], -1
        blank = blank_label(labels)
        for t, label in enumerate(logp.argmax(1)):
            if label != previous and label != blank and labels[label] != "|":
                self.at.append(t / FPS)
                text.append(labels[label])
            previous = label
        self.text = "".join(text)

    def between(self, start: float, end: float) -> str:
        a, b = np.searchsorted(self.at, [start - 0.1, end + 0.1])
        return self.text[a:b]


def fit(line: str, heard: str) -> float:
    return round(fuzz.ratio(letters(line).replace("|", ""), heard) / 100, 2)


def match_transcript(lines, starts, words, heard: Heard) -> list[dict[str, Any]]:
    """Split the transcript into runs of words, each sung as one page line or none."""
    n, count = len(lines), len(words)
    line_sounds = [sound(line) for line in lines]
    sizes = [len(line.split()) for line in lines]
    plain = [letters(line).replace("|", "") for line in lines]
    move = np.full((n + 1, n), JUMP_COST)
    for i in range(n):
        if starts[i]:
            move[:, i] = REPEAT_COST
            move[:i, i] = SKIP_COST  # further down the page beats going back
        move[max(0, i - 3) : i, i] = SKIP_COST
        move[i, i] = REPEAT_COST
        if i:
            move[i - 1, i] = 0.0
    move[n, 0] = 0.0
    best = np.full((count + 1, n + 1), -1e9)  # [words used, last line sung]
    best[0, n] = 0.0
    back: dict[tuple[int, int], tuple[int, int, float, float]] = {}
    for j in range(1, count + 1):
        best[j] = best[j - 1]
        for i in range(j - 1, max(-1, j - 30), -1):
            if i + 1 < j and words[i + 1]["start"] - words[i]["start"] > MAX_WORD_GAP:
                break
            text = sound(" ".join(w["word"] for w in words[i:j]))
            if not text:
                continue
            end = words[j]["start"] if j < count else words[j - 1]["end"]
            audio = heard.between(
                words[i]["start"], min(end, words[j - 1]["end"] + 0.3) - 0.1
            )
            for line in range(n):
                if not 0.4 * sizes[line] <= j - i <= 1.7 * sizes[line] + 2:
                    continue
                alike = fuzz.ratio(line_sounds[line], text) / 100
                if alike < 0.55:
                    continue
                close = LCSseq.similarity(plain[line], audio) / len(plain[line])
                value = SOUND_WEIGHT * alike + (1 - SOUND_WEIGHT) * close - ENOUGH
                if value <= 0:
                    continue
                before = int(np.argmax(best[i] - move[:, line]))
                total = (
                    best[i, before]
                    - move[before, line]
                    + value * len(line_sounds[line])
                )
                if total > best[j, line]:
                    best[j, line] = total
                    back[(j, line)] = (i, before, alike, total)
    sung = []
    j, line = count, int(np.argmax(best[count]))
    while line < n and j > 0:
        step = back.get((j, line))
        if step is None or step[3] != best[j, line]:
            j -= 1
            continue
        i, before, alike, _ = step
        run = words[i:j]
        end = min(run[-1]["end"], run[-1]["start"] + 4.0)
        sung.append({
            "page_line": line, "text": lines[line], "start": run[0]["start"], "end": end,
            "sound": round(alike, 2), "fit": fit(lines[line], heard.between(run[0]["start"], end)),
            "heard": " ".join(w["word"] for w in run), "words": (i, j),
        })  # fmt: skip
        j, line = i, before
    return sung[::-1]


@numba.njit(cache=True)
def best_path(rel, filler, tokens, first, last, move):
    """Viterbi. rel: frames × labels, 0 = the best label in that frame.

    Per line, states alternate letter, gap, letter... `quiet[i]` is "line i was the
    last one sung". Returns, for each frame and line, whether the line ended there,
    when it began and which line came before.
    """
    frames, n, total = rel.shape[0], len(first), len(tokens)
    NEG = -1e9
    score = np.full(total, NEG)
    begun = np.zeros(total, np.int32)
    came = np.zeros(total, np.int32)
    quiet = np.full(n + 1, NEG)
    quiet[n] = 0.0
    ended = np.zeros((frames, n), np.bool_)
    begun_at = np.zeros((frames, n), np.int32)
    came_from = np.zeros((frames, n), np.int32)
    for t in range(frames):
        old = quiet.copy()
        for i in range(n):
            # Work backwards so score[s-1], score[s-2] are still last frame's.
            for s in range(last[i], first[i] - 1, -1):
                best, b, c = score[s], begun[s], came[s]
                if s > first[i] and score[s - 1] > best:
                    best, b, c = score[s - 1], begun[s - 1], came[s - 1]
                letter = (s - first[i]) % 2 == 0
                if (
                    letter
                    and s - 2 >= first[i]
                    and tokens[s] != tokens[s - 2]
                    and score[s - 2] > best
                ):
                    best, b, c = score[s - 2], begun[s - 2], came[s - 2]
                if s == first[i]:
                    for p in range(n + 1):
                        v = old[p] - move[p, i]
                        if v > best:
                            best, b, c = v, t, p
                score[s] = best + rel[t, tokens[s]] - (0.0 if letter else STRETCH)
                begun[s], came[s] = b, c
        for i in range(n + 1):
            quiet[i] = old[i] + filler[t]
        for i in range(n):
            e = last[i]
            if score[e] > quiet[i]:
                quiet[i] = score[e]
                ended[t, i] = True
                begun_at[t, i], came_from[t, i] = begun[e], came[e]
    return quiet, ended, begun_at, came_from


def blank_label(labels) -> int:
    return next(i for i, c in enumerate(labels) if c in ("-", "[pad]", "<pad>", "<s>"))


def match_audio(logp, labels, lines, starts, offset: float) -> list[dict[str, Any]]:
    """The page lines that best explain a stretch of audio, from the audio alone."""
    index = {c: i for i, c in enumerate(labels)}
    blank = blank_label(labels)
    rel = np.maximum(logp - logp.max(1, keepdims=True), FLOOR).astype(np.float64)
    filler = np.maximum(rel[:, blank], -FILLER)
    tokens: list[int] = []
    first, last = [], []
    for line in lines:
        first.append(len(tokens))
        for char in letters(line):
            tokens += [index[char], blank]
        tokens.pop()
        last.append(len(tokens) - 1)
    n = len(lines)
    move = np.full((n + 1, n), START + JUMP)
    for i in range(n):
        if starts[i]:
            move[:, i] = START + REPEAT
        move[i, i] = START + REPEAT
        if i:
            move[i - 1, i] = START
    move[n] = START + REPEAT
    quiet, ended, begun_at, came_from = best_path(
        rel, filler, np.array(tokens), np.array(first), np.array(last), move
    )
    sung = []
    line, t = int(np.argmax(quiet)), len(rel) - 1
    while t >= 0 and line < n:
        if not ended[t, line]:
            t -= 1
            continue
        begin, before = int(begun_at[t, line]), int(came_from[t, line])
        sung.append({
            "page_line": line, "text": lines[line],
            "start": offset + begin / FPS, "end": offset + (t + 1) / FPS, "from_audio": True,
        })  # fmt: skip
        t, line = begin - 1, before
    return sung[::-1]


def ending_unsung(item: dict[str, Any], heard: Heard) -> bool:
    """Neither the transcript nor the audio has the line's last word."""
    short = item["text"].rsplit(" ", 1)[0]
    if len(short.split()) < 3:
        return False
    audio = heard.between(item["start"], item["end"])
    if fit(short, audio) <= fit(item["text"], audio):
        return False
    said = sound(item.get("heard", ""))
    return not said or fuzz.ratio(sound(short), said) > fuzz.ratio(
        sound(item["text"]), said
    )


def drop_unsung_endings(kept: list[dict[str, Any]], heard: Heard) -> None:
    """Leave off a last word that's missing most times the line is sung.

    One missing word proves nothing (the last word is often the hardest to hear),
    and losing a sung word is worse than showing an extra one.
    """
    for text in {item["text"] for item in kept}:
        same = [item for item in kept if item["text"] == text]
        unsung = [item for item in same if ending_unsung(item, heard)]
        if len(unsung) >= 3 and len(unsung) > len(same) / 2:
            for item in unsung:
                item["full_text"], item["text"] = text, text.rsplit(" ", 1)[0]


def in_page_order(sung) -> set[int]:
    """The sung lines that are the page read once, top to bottom. The rest are added."""
    best: list[tuple[int, list[int]]] = []
    for k, item in enumerate(sung):
        options = [
            b for j, b in enumerate(best) if sung[j]["page_line"] < item["page_line"]
        ]
        longest = max(options, key=lambda b: b[0], default=(0, []))
        best.append((longest[0] + 1, longest[1] + [k]))
    return set(max(best, key=lambda b: b[0], default=(0, []))[1])


def seconds(intervals) -> float:
    return sum(b - a for a, b in intervals)


def fill_song(song: dict[str, Any]) -> dict[str, Any]:
    data = np.load(HERE / "results" / f"{song['id']}.npz")
    logp, labels = data["logp"], [str(c) for c in data["labels"]]
    singing = json.loads(str(data["singing"]))
    lead = [tuple(i) for i in singing["lead"]]
    voice = union(lead, [tuple(i) for i in singing["backing"] or []])
    lines, starts = page_lines(song["web_lyrics"])
    # Whisper's made-up words ("Thank you" over a solo) sit where nobody sings.
    words = [
        w for w in song["transcript_words"]
        if letters(w["word"]) and intersect([(w["start"] - 0.2, w["start"] + 0.6)], voice)
    ]  # fmt: skip
    heard = Heard(logp, labels)
    kept = match_transcript(lines, starts, words, heard)
    matched = {k for item in kept for k in range(*item["words"])}
    unsure = []

    # Words step 1 couldn't place are tried here too: the audio may know the line.
    claimed = union([(i["start"], i["end"]) for i in kept])
    for a, b in subtract(voice, claimed):
        if b - a < MIN_GAP_SECONDS:
            continue
        a = max(0.0, a - 0.1)
        for item in match_audio(
            logp[int(a * FPS) : int(b * FPS) + 5], labels, lines, starts, a
        ):
            item["fit"] = fit(item["text"], heard.between(item["start"], item["end"]))
            good = item["fit"] >= MIN_FIT and len(letters(item["text"])) >= MIN_LETTERS
            (kept if good else unsure).append(item)
    for item in kept:
        if item.get("from_audio"):
            matched |= {
                k
                for k, w in enumerate(words)
                if item["start"] - 0.2 <= w["start"] < item["end"]
            }
    kept.sort(key=lambda i: i["start"])
    drop_unsung_endings(kept, heard)
    ordered = in_page_order(kept)
    for k, item in enumerate(kept):
        item["kind"] = "page" if k in ordered else "repeat"

    runs: list[list[dict[str, Any]]] = []
    previous = -2
    for k, w in enumerate(words):
        if k in matched:
            continue
        if k == previous + 1 and w["start"] - words[previous]["end"] < 1.0:
            runs[-1].append(w)
        else:
            runs.append([w])
        previous = k
    guesses = []
    for run in runs:
        start, end = run[0]["start"], min(run[-1]["end"], run[-1]["start"] + 4.0)
        text = " ".join(w["word"] for w in run)
        guess = {"start": start, "end": end, "text": text, "kind": "guess"}
        guess["fit"] = fit(text, heard.between(start, end))
        if len(run) >= MIN_GUESS_WORDS:
            (guesses if guess["fit"] >= MIN_GUESS_FIT else unsure).append(guess)
    shown = union([(i["start"], i["end"]) for i in kept])
    blanks = [
        {"start": a, "end": b, "kind": "blank", "text": "",
         "heard": " ".join(w["word"] for w in words if a - 0.1 <= w["start"] < b)}
        for a, b in subtract(lead, union(shown, [(g["start"], g["end"]) for g in guesses]))
        if b - a >= MIN_BLANK_SECONDS
    ]  # fmt: skip
    used = {i["page_line"] for i in kept}
    return {
        "id": song["id"], "title": song["title"],
        "lines": sorted(kept + guesses + blanks, key=lambda i: i["start"]),
        "unsure": unsure,
        "unused": [line for i, line in enumerate(lines) if i not in used],
        "page_count": len(lines),
        "lead_seconds": round(seconds(lead), 1),
        "lead_covered": round(seconds(intersect(lead, shown)), 1),
    }  # fmt: skip


def main() -> None:
    results = [fill_song(song) for song in json.loads(SONGS.read_text())]
    (HERE / "results/filled.json").write_text(json.dumps(results, indent=1))
    for r in results:
        count = {
            k: sum(i["kind"] == k for i in r["lines"])
            for k in ("page", "repeat", "guess", "blank")
        }
        print("#####", r["title"][:30], count, "of", r["page_count"], "unsure", len(r["unsure"]),
              "lead covered", r["lead_covered"], "/", r["lead_seconds"])  # fmt: skip
        if "-v" in sys.argv:
            for i in sorted(r["lines"] + r["unsure"], key=lambda i: i["start"]):
                print(f"{i['start']:6.1f}-{i['end']:6.1f} {'UNSURE' if i in r['unsure'] else i['kind']:7}"
                      f"{i.get('fit','')!s:5}{i.get('sound','')!s:5}{i['text'][:60]}   <<{i.get('heard','')[:60]}>>")  # fmt: skip
            print("UNUSED", r["unused"])


if __name__ == "__main__":
    main()

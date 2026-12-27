"""Shared by the line-break benchmark: the songs, the app's input words, today's lines and the scores."""

import functools
import json
import re
import sys
from pathlib import Path

from fix import RESULTS, load, plain
from gaps import skipped
from score import BAD_REFERENCE, pairs, reference

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from app.services.lyrics_line_split import _ending, split_words_into_lines  # noqa: E402

SKIPPED_SECONDS = 6  # the app's SKIPPED_MIN_SECONDS
LONG, SHORT = 12, 2


def app_input(song_id: str) -> tuple[list[dict], list[int]]:
    """The app's words (turbo, plus small where turbo skips) and today's lines, as the
    index of each line's last word. Turbo's lines are the ones the app's splitter made
    when it transcribed; small's passages are segments of their own, as in the app."""
    turbo, small = (load(m, song_id)["words"] for m in ("turbo", "small"))
    tagged = [(w["start"], i, dict(w), ("t", w["line_index"])) for i, w in enumerate(turbo)]
    for n, run in enumerate(skipped(turbo, small, SKIPPED_SECONDS)):
        for k, line in enumerate(split_words_into_lines([dict(w) for w in run])):
            tagged += [(w["start"], 10**6 + i, w, ("s", n, k)) for i, w in enumerate(line)]
    tagged.sort(key=lambda t: t[0])  # stable, so equal starts keep their order
    words = [t[2] for t in tagged]
    ends = [i for i in range(len(words)) if i + 1 == len(words) or tagged[i][3] != tagged[i + 1][3]]
    return words, ends


def rows(words: list[dict], ends) -> list[list[dict]]:
    out, first = [], 0
    for end in sorted(set(ends) | {len(words) - 1}):
        out.append(words[first : end + 1])
        first = end + 1
    return out


def ends_of(lines: list[list]) -> list[int]:
    total, out = 0, []
    for line in lines:
        total += len(line)
        out.append(total - 1)
    return out


@functools.cache
def songs(name: str = "songs.json", group: str = "known") -> list[dict]:
    """Scored songs with words, today's ends, and for every word whether the real lyrics
    end a line there (None: the word isn't in the real lyrics)."""
    out = []
    for song in json.loads((RESULTS / name).read_text()):
        if song["group"] != group or song["title"] == "Elizabeth":
            continue
        song["words"], song["now"] = app_input(song["id"])
        if group == "known":
            ref = reference(song["lyrics"])
            flat = sum(ref, [])
            texts = [plain(" ".join(w["word"] for w in song["words"]))]
            texts += [plain(" ".join(w["word"] for w in load(m, song["id"])["words"])) for m in ("small", "turbo")]
            wrong = min(pairs(flat, t)[-1] for t in texts) / len(flat)
            if wrong > BAD_REFERENCE:
                print("left out, lyrics don't fit the recording:", song["title"], f"{wrong:.0%}")
                continue
            match = pairs(texts[0], flat)
            real_ends = set(ends_of(ref))
            song["truth"], token = [], 0
            for w in song["words"]:
                token += len(plain(w["word"]))
                at = match.get(token - 1) if plain(w["word"]) and token else None
                song["truth"].append(None if at is None else at in real_ends)
        out.append(song)
    return out


def score(found: list[tuple[dict, list[int]]]) -> dict:
    """Same counting as score.breaks(), summed over songs."""
    right = ours = real = long = short = lines = 0
    for song, ends in found:
        truth, ends = song["truth"], set(ends) | {len(song["words"]) - 1}
        right += sum(truth[e] is True for e in ends)
        ours += sum(truth[e] is not None for e in ends)
        real += sum(t is True for t in truth)
        sizes = [len(r) for r in rows(song["words"], ends)]
        long += sum(s > LONG for s in sizes)
        short += sum(s <= SHORT for s in sizes)
        lines += len(sizes)
    return dict(found=right / real, real=right / ours, f1=2 * right / (ours + real), long=long, short=short, lines=lines)


def show(name: str, found) -> dict:
    s = score(found)
    print(f"{name:44} found {s['found']:.1%}  real {s['real']:.1%}  F1 {s['f1']:.1%}  >12w {s['long']:3}  1-2w {s['short']:3}  of {s['lines']}", flush=True)
    return s


def text(words) -> str:
    return " ".join(w["word"] for w in words)


def letters(word: str) -> str:
    return re.sub(r"[^\w']", "", word.replace("’", "'"))

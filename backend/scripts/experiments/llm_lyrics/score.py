#!/usr/bin/env python3
"""Score the fixed transcripts against the known lyrics. No GPU, no LLM.

    python score.py qwen4-low [--set dev|test] [--show]

Fixed / broken count the real lyrics' words that became right / stopped being
right, next to Whisper turbo. Songs where every transcript is over 60% wrong
are left out: their stored lyrics don't fit the recording.
"""

import argparse
import json
import re
from bisect import bisect_left
from difflib import SequenceMatcher

from fix import BASE, DEV_SONGS, RESULTS, load, plain, song_lines
from rapidfuzz import fuzz

KNOWS_SONG = 0.5  # share of the probe's words that are the real next lines
WORSE_FIT = 0.05
BAD_REFERENCE = 0.6


def reference(lrc: str) -> list[list[str]]:
    lines = (re.sub(r"\[[^\]]*\]", " ", line) for line in lrc.splitlines())
    return [words for line in lines if (words := plain(line))]


def pairs(a: list[str], b: list[str]) -> dict[int, int]:
    """Words of a matched to words of b, in order, by edit distance."""
    cost = [[i + j if not i or not j else 0 for j in range(len(b) + 1)] for i in range(len(a) + 1)]
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            cost[i][j] = min(cost[i - 1][j - 1] + (a[i - 1] != b[j - 1]), cost[i - 1][j] + 1, cost[i][j - 1] + 1)
    i, j, found = len(a), len(b), {}
    while i and j:
        if cost[i][j] == cost[i - 1][j - 1] + (a[i - 1] != b[j - 1]):
            if a[i - 1] == b[j - 1]:
                found[i - 1] = j - 1
            i, j = i - 1, j - 1
        elif cost[i][j] == cost[i - 1][j] + 1:
            i -= 1
        else:
            j -= 1
    found[-1] = cost[-1][-1]  # the number of errors
    return found


def edits(tag: str, task: str, song_id: str) -> dict[int, str]:
    answer = load(f"llm/{tag}/{task}", song_id)["text"]
    found = re.search(r"\[\s*(\{.*\})?\s*\]", answer, re.S)
    if not found:
        raise ValueError(f"no JSON list in {song_id}: {answer[-120:]!r}")
    return {int(e["line"]): str(e["text"]) for e in json.loads(found.group(0))}


def real_edits(lines: list[dict], changes: dict[int, str]) -> dict[int, str]:
    return {i: t for i, t in changes.items() if 0 <= i < len(lines) and plain(t) != plain(lines[i]["a"])}


def fits(song_id: str, lines: list[dict], changes: dict[int, str]) -> dict[int, str]:
    """The audio check: drop edits that match the heard letters clearly worse."""
    heard = load("letters", song_id)

    def fit(text: str, line: dict) -> float:
        first, last = (bisect_left(heard["at"], t) for t in (line["start"] - 0.1, line["end"] + 0.1))
        return fuzz.ratio("".join(plain(text)), heard["text"][first:last].lower().replace("'", "")) / 100

    return {
        i: text
        for i, text in changes.items()
        if fit(text, lines[i]) >= (fit(lines[i]["a"], lines[i]) - WORSE_FIT if lines[i]["a"] else 0.4)
    }


def text_of(lines: list[dict], changes: dict[int, str]) -> list[str]:
    return plain(" ".join(changes.get(i, line["a"]) for i, line in enumerate(lines)))


def vote(base: list[str], second: list[str], third: list[str]) -> list[str]:
    """No LLM: change the base only where the other two agree with each other."""

    def match(a, b):
        return SequenceMatcher(None, a, b, autojunk=False)

    agreed = {b.a + k for b in match(second, third).get_matching_blocks() for k in range(b.size)}
    in_third = {b.a + k for b in match(base, third).get_matching_blocks() for k in range(b.size)}
    out: list[str] = []
    for op, a, b, c, d in match(base, second).get_opcodes():
        others_agree = set(range(c, d)) <= agreed and not set(range(a, b)) & in_third
        out += second[c:d] if op != "equal" and others_agree else base[a:b]
    return out


def breaks(lines: list[list[str]], ref: list[list[str]]) -> tuple[int, int, int]:
    """Line ends that are also line ends in the real lyrics: (right, ours, theirs)."""
    ours, theirs = sum(lines, []), sum(ref, [])
    match = pairs(ours, theirs)

    def ends(rows):
        total, found = 0, set()
        for row in rows:
            total += len(row)
            found.add(total - 1)
        return found

    matched = set(match) - {-1}
    mine = {match[e] for e in ends(lines) & matched}
    real = ends(ref) & {match[m] for m in matched}
    return len(mine & real), len(mine), len(real)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("tag")
    parser.add_argument("--set", default="test", choices=("dev", "test"))
    parser.add_argument("--show", action="store_true")
    args = parser.parse_args()
    known = [s for s in json.loads((RESULTS / "songs.json").read_text()) if s["group"] == "known"]
    known = known[:DEV_SONGS] if args.set == "dev" else known[DEV_SONGS:]
    totals: dict = {}
    break_totals: dict = {}
    seconds: dict = {}
    for song in known:
        if song["title"] == "Elizabeth":  # its stored lyrics were made from a transcript
            continue
        sid = song["id"]
        try:
            ref_lines = reference(song["lyrics"])
            ref = sum(ref_lines, [])
            small, turbo = (plain(" ".join(w["word"] for w in load(k, sid)["words"])) for k in ("small", "turbo"))
            qwen = plain(" ".join(load("qwen_text", sid)))
        except FileNotFoundError:
            print("no transcripts:", song["title"])
            continue
        texts = {"A small": small, "B turbo": turbo, "qwen": qwen, "vote (no LLM)": vote(turbo, qwen, small)}
        for name, task in (("C LLM on small", "one"), ("C2 LLM on turbo", "turbo"), ("D LLM, all three", "three")):
            lines = song_lines(sid, BASE[task])
            try:
                changes = real_edits(lines, edits(args.tag, task, sid))
                seconds.setdefault(task, []).append(load(f"llm/{args.tag}/{task}", sid)["seconds"])
            except FileNotFoundError:
                continue
            except ValueError as exc:
                print("unreadable answer, counted as no change:", song["title"], task, str(exc)[:160])
                changes = {}
            texts[name] = text_of(lines, changes)
            kept = fits(sid, lines, changes)
            texts[name + " + audio"] = text_of(lines, kept)
            if args.show:
                for i, text in changes.items():
                    print(f"{song['title'][:18]:18} {task:5} {'keep' if i in kept else 'DROP'} {lines[i]['a']!r} -> {text!r}")
        match = {name: pairs(ref, text) for name, text in texts.items()}
        if min(m[-1] for m in match.values()) / len(ref) > BAD_REFERENCE:
            print("left out, lyrics don't fit the recording:", song["title"])
            continue
        try:
            answer = plain(load(f"llm/{args.tag}/probe", sid)["text"])
            group = "knows" if len(answer) > 8 and sum(b.size for b in SequenceMatcher(None, answer, ref[:120], autojunk=False).get_matching_blocks()) / len(answer) > KNOWS_SONG else "new"
        except FileNotFoundError:
            group = "?"
        base = set(match["B turbo"])
        for name, m in match.items():
            for g in ("all", group):
                t = totals.setdefault(g, {}).setdefault(name, [0, 0, 0, 0, 0])
                for k, v in enumerate((m[-1], len(ref), len(set(m) - base), len(base - set(m)), 1)):
                    t[k] += v
        try:
            answer = [w for line in load(f"llm/{args.tag}/lines", sid)["text"].splitlines() if (w := plain(line))]
            same = sum(answer, []) == small
            now: dict[int, list[str]] = {}
            for w in load("small", sid)["words"]:
                now.setdefault(w["line_index"], []).extend(plain(w["word"]))
            current = [w for w in now.values() if w]
            for name, rows in (("now", current), ("LLM", answer if same else current)):
                t = break_totals.setdefault(name, [0, 0, 0])
                for k, v in enumerate(breaks(rows, ref_lines)):
                    t[k] += v
            break_totals.setdefault("same words", []).append(same)
        except FileNotFoundError:
            pass
    for group, rows in totals.items():
        print(f"\n{group}: {next(iter(rows.values()))[4]} songs\n{'':24}{'wrong':>8}{'fixed':>7}{'broken':>8}")
        for name, (errors, words, fixed, broken, _) in rows.items():
            print(f"{name:24}{errors / words:8.1%}{fixed:7}{broken:8}")
    for name in ("now", "LLM"):
        if name in break_totals:
            right, ours, theirs = break_totals[name]
            print(f"line breaks {name}: {right / ours:.0%} of ours are real, {right / theirs:.0%} of the real ones found")
    if "same words" in break_totals:
        print("line breaks: words unchanged in", sum(break_totals["same words"]), "of", len(break_totals["same words"]))
    print("seconds per song:", {k: round(sum(v) / len(v), 1) for k, v in seconds.items()})


if __name__ == "__main__":
    main()

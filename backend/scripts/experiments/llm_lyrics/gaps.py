#!/usr/bin/env python3
"""Turbo sometimes skips a whole passage. Where it does, use small's words. No GPU.

    python scripts/experiments/llm_lyrics/gaps.py
"""

import json
import os

from fix import RESULTS, load, plain
from rapidfuzz.distance import Levenshtein
from score import reference

MIN_WORDS = 4


def skipped(base: list[dict], other: list[dict], seconds: float) -> list[list[dict]]:
    """Runs of `other`'s words inside stretches of `seconds` or more with no word of `base`."""
    starts = [w["start"] for w in base]
    edges = [-1.0, *starts, 1e9]
    runs = []
    for a, b in zip(edges, edges[1:]):
        if b - a < seconds:
            continue
        run = [w for w in other if a + 1.0 < w["start"] < b - 0.5]
        if len(run) >= MIN_WORDS:
            runs.append(run)
    return runs


def merged(base: list[dict], other: list[dict], seconds: float) -> list[dict]:
    return sorted(base + sum(skipped(base, other, seconds), []), key=lambda w: w["start"])


def main() -> None:
    known = [s for s in json.loads((RESULTS / os.environ.get("LLM_LYRICS_SONGS", "songs.json")).read_text()) if s["group"] == "known" and s["title"] != "Elizabeth"]
    totals: dict = {}
    for song in known:
        truth = sum(reference(song["lyrics"]), [])
        small, turbo = (load(m, song["id"])["words"] for m in ("small", "turbo"))
        ways = {"small": small, "turbo": turbo, **{f"turbo + small in {s}s gaps": merged(turbo, small, s) for s in (4, 6, 8, 12)}}
        for extra in ("small15", "turbo15"):
            if (RESULTS / extra / f"{song['id']}.json").exists():
                ways[extra] = load(extra, song["id"])["words"]
        if "turbo15" in ways:
            ways["turbo15 + small in 6s gaps"] = merged(ways["turbo15"], small, 6)
        shown = []
        for name, words in ways.items():
            ops = Levenshtein.editops(truth, plain(" ".join(w["word"] for w in words)))
            kinds = [sum(o.tag == t for o in ops) for t in ("replace", "delete", "insert")]
            total = totals.setdefault(name, [0, 0, 0, 0])
            for i, n in enumerate((*kinds, len(truth))):
                total[i] += n
            shown.append(f"{sum(kinds) / len(truth):.0%}")
        runs = skipped(turbo, small, 6)
        if runs:
            print(f"{song['title'][:26]:26}", *shown, "|", *(f"{r[0]['start']:.0f}-{r[-1]['start']:.0f}s {len(r)}w {' '.join(w['word'] for w in r)[:60]!r}" for r in runs))
    for name, (misheard, missed, added, words) in totals.items():
        print(f"{name:28} wrong {(misheard + missed + added) / words:.1%}  misheard {misheard / words:.1%} missed {missed / words:.1%} made up {added / words:.1%}")


if __name__ == "__main__":
    main()

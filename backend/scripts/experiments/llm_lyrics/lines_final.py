#!/usr/bin/env python3
"""Final numbers on songs_new.json, with everything fitted on songs.json. "page" then builds the comparison page's songs.

    python lines_final.py [page]
"""

import json
import random
import subprocess
import sys
from pathlib import Path
from statistics import mean

import numpy as np
from lines_common import RESULTS, show, songs, text
from lines_llm import ends_from
from lines_rules import best_lines, cross_validated, features, fit, hits, f1_of, GRID, rules, with_capitals

LINES = RESULTS / "lines"
WAY = {"qwen3.5-0.8b": "locked", "minicpm5-2b": "lockedsec", "gemma-4-e4b": "lockedsec", "qwen3.5-4b": "lockedsec", "qwen3.5-9b": "lockedsec", "qwen4-35b": "rewrite"}
PAGE_MODEL = "qwen3.5-4b"
PAGE_SONGS = ["Don't Blink", "Only Love", "London Sunshine", "Back in the Day", "Jolene", "Just a Kiss", "Crazy (live From the Basement)", "Waiting in Vain", "Outnumbered", "Pain"]


def answer(model: str, song: dict) -> dict | None:
    path = LINES / model / WAY[model] / f"{song['id']}.json"
    return json.loads(path.read_text()) if path.exists() else None


def with_odds(model: str, dev: list[dict]):
    """The rules plus the model's odds, fitted on the tuning songs: a function from song to line ends."""
    extra = {s["id"]: np.array(answer(model, s)["odds"]).reshape(-1, 1) for s in dev}
    _, odds = cross_validated(dev, extra)
    costs = max(GRID, key=lambda g: f1_of(sum(np.array(hits(s, best_lines(odds[s["id"]], *g))) for s in dev)))
    fitted = fit(dev, extra)

    def lines(song):
        x = np.hstack([features(song["words"]), np.array(answer(model, song)["odds"]).reshape(-1, 1)])
        return best_lines(fitted.decision_function(x), *costs)

    return lines


def page(saved, mixed) -> None:
    pool = {s["title"]: s for s in [*songs("songs_new.json"), *songs("songs.json", "target")]}
    shown, key, shuffle = [], {}, random.Random(20261207)
    (LINES / "audio").mkdir(exist_ok=True)
    for title in PAGE_SONGS:
        song = pool[title]
        words = song["words"]
        ways = [("today", song["now"]), ("rules", rules(words, saved)), (f"rules + {PAGE_MODEL}", mixed(song))]
        shuffle.shuffle(ways)
        key[song["id"]] = dict(title=title, columns={i + 1: name for i, (name, _) in enumerate(ways)})
        ends = [set(e) | {len(words) - 1} for _, e in ways]
        blocks, first = [], 0
        for stop in sorted(set.intersection(*ends)):  # rows where all three break
            columns = []
            for e in ends:
                lines, at = [], first
                for end in sorted(x for x in e if first <= x <= stop):
                    lines.append(dict(text=text(words[at : end + 1]), start=words[at]["start"], until=words[end + 1]["start"] if end + 1 < len(words) and words[end + 1]["start"] - words[end]["end"] < 3 else words[end]["end"] + 0.5))
                    at = end + 1
                columns.append(lines)
            blocks.append(dict(columns=columns, differs=not columns[0] == columns[1] == columns[2]))
            first = stop + 1
        shown.append(dict(id=song["id"], title=title, artist=song["artist"], target=song["group"] == "target", blocks=blocks))
        audio = LINES / "audio" / f"{song['id']}.mp3"
        if not audio.exists():  # constant bitrate, so jumping to a line lands on it
            subprocess.run(["ffmpeg", "-v", "error", "-i", Path(song["vocals"]).with_name("original.mp3"), "-vn", "-b:a", "160k", audio], check=True)
        print(title, sum(b["differs"] for b in blocks), "of", len(blocks), "rows differ")
    (LINES / "page.json").write_text(json.dumps(shown))
    (LINES / "key.json").write_text(json.dumps(key, indent=1))


def main() -> None:
    dev = songs()
    for s in dev:
        s["x"] = features(s["words"])
    saved = json.loads((LINES / "rules.json").read_text())
    if sys.argv[1:] == ["page"]:
        return page(saved, with_odds(PAGE_MODEL, dev))
    new = songs("songs_new.json")
    print(len(new), "songs")
    show("today", [(s, s["now"]) for s in new])
    show("today + capitals", [(s, with_capitals(s["words"], *saved["simple"])) for s in new])
    show("rules", [(s, rules(s["words"], saved)) for s in new])
    for model, way in WAY.items():
        got = [answer(model, s) for s in new]
        if not all(got):
            print(model, "isn't finished:", sum(map(bool, got)), "of", len(new))
            continue
        ends = [ends_from(way, s, a, copy=True)[0] for s, a in zip(new, got)]
        show(f"{model} {way}", list(zip(new, ends)))
        print(f"    words changed {sum(not ends_from(way, s, a)[1] for s, a in zip(new, got))}, {mean(a['seconds'] for a in got):.1f} s a song, slowest {max(a['seconds'] for a in got):.0f}, GPU {max(a.get('gpu_mib', 0) for a in got)} MiB, RAM {max(a.get('ram_mib', 0) for a in got)} MiB")
        if way.startswith("locked"):
            lines = with_odds(model, dev)
            show(f"{model} + rules", [(s, lines(s)) for s in new])


if __name__ == "__main__":
    main()

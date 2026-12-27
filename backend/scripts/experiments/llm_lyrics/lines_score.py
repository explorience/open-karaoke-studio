#!/usr/bin/env python3
"""Score every cached answer. No GPU. "+ rules" adds the LLM's odds to the rules' cues (weights fitted on other songs).

    python lines_score.py
"""

import json
from statistics import mean

import numpy as np
from lines_common import RESULTS, show, songs
from lines_llm import ends_from
from lines_rules import cross_validated, features


def answers(folder, data):
    found = {s["id"]: json.loads(p.read_text()) for s in data if (p := folder / f"{s['id']}.json").exists()}
    return found if len(found) == len(data) else None  # only finished runs


def main() -> None:
    data = songs()
    for s in data:
        s["x"] = features(s["words"])
    show("today", [(s, s["now"]) for s in data])
    show("rules, unseen songs", cross_validated(data)[0])
    for folder in sorted((RESULTS / "lines").glob("*/*/")):
        got = answers(folder, data)
        if not got:
            continue
        name = f"{folder.parent.name} {folder.name}"
        ends = {s["id"]: ends_from(folder.name, s, got[s["id"]]) for s in data}
        show(name, [(s, ends[s["id"]][0]) for s in data])
        a = list(got.values())
        print(f"    unusable {sum(not ok for _, ok in ends.values())}, {mean(x['seconds'] for x in a):.1f} s a song, slowest {max(x['seconds'] for x in a):.0f}, GPU {max(x.get('gpu_mib', 0) for x in a)} MiB, RAM {max(x['ram_mib'] for x in a)} MiB")
        if folder.name.startswith("rewrite"):
            show(name + ", breaks copied", [(s, ends_from(folder.name, s, got[s["id"]], copy=True)[0]) for s in data])
        if folder.name.startswith("locked"):
            extra = {s["id"]: np.array(got[s["id"]]["odds"]).reshape(-1, 1) for s in data}
            show(name + " + rules", cross_validated(data, extra)[0])


if __name__ == "__main__":
    main()

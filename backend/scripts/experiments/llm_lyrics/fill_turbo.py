#!/usr/bin/env python3
"""Does filling in a web page's repeats work as well from a turbo transcript?

The page is the song's real lyrics with every repeated line left out; the
filled lyrics are compared with the whole text. GPU, read-only, run from backend/.
"""

import json
import re
from pathlib import Path
from statistics import mean, median

import prod_quiet
import transcribe
from fix import load, plain
from gaps import merged
from rapidfuzz.distance import Levenshtein

from app.services.lyrics_alignment import hear_letters, shared_alignment_inputs
from app.services.lyrics_fill import fill_lyrics
from app.services.singing_map import measure_singing_map

rows: dict = {"small": [], "turbo": [], "both": []}  # both: turbo, with small's words where turbo skipped
for song in json.loads(transcribe.SONGS.read_text()):
    if song["group"] != "known" or song["title"] == "Elizabeth":
        continue
    lines = [re.sub(r"\[[^\]]*\]", "", line).strip() for line in song["lyrics"].splitlines()]
    seen: set = set()
    page = []
    for line in lines:
        key = " ".join(plain(line))
        if not key or key not in seen:
            page.append(line)
        seen.add(key)
    truth, once = (plain(" ".join(x)) for x in (lines, page))
    if len(once) > 0.9 * len(truth):
        continue  # hardly any repeats to fill in
    prod_quiet.wait()
    with shared_alignment_inputs():
        letters = hear_letters(Path(song["vocals"]))
    singing = measure_singing_map(Path(song["vocals"]).parent)
    shown = [f"{song['title'][:26]:26} page {Levenshtein.distance(truth, once) / len(truth):.0%}"]
    words = {m: load(m, song["id"])["words"] for m in ("small", "turbo")}
    words["both"] = merged(words["turbo"], words["small"], 6)
    for model in rows:
        filled = fill_lyrics("\n".join(page), words[model], letters, singing)
        text = plain(" ".join(line.text for line in filled.lines)) if filled else []
        wrong = Levenshtein.distance(truth, text) / len(truth)
        rows[model].append((wrong, filled.covered_share if filled else 0, filled.count("guess") if filled else 0, len(filled.lost) if filled else len(page)))
        shown.append(f"{model} {wrong:.0%}")
    print(*shown, flush=True)
for model, got in rows.items():
    print(model, len(got), "songs: words wrong mean {:.1%} median {:.1%}".format(mean(g[0] for g in got), median(g[0] for g in got)), "covered", round(mean(g[1] for g in got), 2), "guessed lines", sum(g[2] for g in got), "lost lines", sum(g[3] for g in got))

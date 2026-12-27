#!/usr/bin/env python3
"""Line breaks without an LLM. Tuned on songs.json only; prints scores for songs the weights didn't see.

    python lines_rules.py            tune, print, and save the weights to results/lines/rules.json
"""

import json
import math
import re
from itertools import product

import numpy as np
from lines_common import RESULTS, _ending, ends_of, letters, plain, show, songs, split_words_into_lines

OUT = RESULTS / "lines"
MAX_WORDS = 12
PAUSE = 0.3
# Words a lyric line seldom ends with, and words one often starts with.
NOT_LAST = set("a an the my your his her our their its of to and or but if in on at for from with by as into than that is are was were am be been im youre were theyre ive youve weve ill youll well the i we he she they who when where so just gonna wanna gotta cant dont wont didnt could would should can will not no".split()) - {"well", "no", "so", "that", "on", "in", "not"}
FIRST = set("and but or so when if cause because i im ive ill id you youre we were he she they its theres what why how where who oh yeah hey well no now then dont cant let lets got just this that the my all every in on with for to as like".split())
PRONOUN_I = re.compile(r"I('|$)")


def capital(word: str) -> bool:
    w = letters(word)
    return w[:1].isupper() and not PRONOUN_I.match(w)


def rhyme_part(word: str) -> str:
    w = "".join(plain(word))
    found = re.search(r"[aeiouy]+[^aeiouy]*e?$", w)
    return found.group(0) if found and len(w) > 1 else w


NAMES = "comma stop I cap_sure cap_name pause long_pause pause_x_cap held not_last first repeat same_break same_no rhyme".split()


def features(words: list[dict]) -> np.ndarray:
    """One row per gap between words."""
    n = len(words) - 1
    key = ["".join(plain(w["word"])) for w in words]
    lower = {k for k, w in zip(key, words) if letters(w["word"])[:1].islower()}
    gaps = [max(0.0, words[i + 1]["start"] - words[i]["end"]) for i in range(n)]
    ends = [_ending(w) for w in words]
    stop = [e.endswith((".", "?", "!")) for e in ends]
    caps = [capital(words[i + 1]["word"]) for i in range(n)]
    sure = [caps[i] and (key[i + 1] in lower or key[i + 1] in FIRST) for i in range(n)]
    cue = [stop[i] or sure[i] or (caps[i] and gaps[i] > PAUSE) for i in range(n)]
    held = np.median([w["end"] - w["start"] for w in words]) if words else 0.3
    by_context: dict = {}
    for i in range(n):
        by_context.setdefault((*key[max(0, i - 1) : i + 1], "|", *key[i + 1 : i + 3]), []).append(i)
    same = {}
    for members in by_context.values():
        for i in members:
            others = [cue[j] for j in members if j != i]
            same[i] = (sum(others) / len(others), 1 - sum(others) / len(others)) if others else (0, 0)
    rhymes = [rhyme_part(w["word"]) for w in words]
    out = []
    for i in range(n):
        repeat = any(
            i - k + 1 >= 0 and key[i - k + 1 : i + 1] == key[i + 1 : i + 1 + k] and len(set(key[i + 1 : i + 1 + k])) > 1
            for k in range(2, 10)
        )
        rhyme = any(
            cue[j] and rhymes[j] == rhymes[i] and key[j] != key[i]
            for j in [*range(max(0, i - 24), i - 2), *range(i + 3, min(n, i + 25))]
        )
        p = math.log1p(4 * min(gaps[i], 3.0))
        out.append([
            ends[i].endswith((",", ";", ":")), stop[i], bool(PRONOUN_I.match(letters(words[i + 1]["word"]))),
            sure[i], caps[i] and not sure[i], p, gaps[i] > 1.25, p * caps[i],
            min(3.0, (words[i]["end"] - words[i]["start"]) / max(held, 0.1)) / 3,
            key[i] in NOT_LAST, key[i + 1] in FIRST, repeat, *same[i], rhyme,
        ])
    return np.array(out, dtype=float).reshape(n, -1)


def best_lines(odds, bias: float, short: float, slope: float, easy: int = 8) -> list[int]:
    """The breaks with the best total: each gap's log odds, less a cost for very short and long lines."""
    n = len(odds) + 1
    best, back = [0.0] + [-1e18] * n, [0] * (n + 1)
    for end in range(1, n + 1):
        gain = odds[end - 1] + bias if end < n else 0.0
        for size in range(1, min(MAX_WORDS, end) + 1):
            cost = short * max(0, 3 - size) + slope * max(0, size - easy)
            value = best[end - size] + gain - cost
            if value > best[end]:
                best[end], back[end] = value, end - size
    out, at = [], n
    while at:
        out.append(at - 1)
        at = back[at]
    return out[::-1]


def with_capitals(words, pause=1.25, cap_pause=None, low_pause=None) -> list[int]:
    """Today's rules plus: a capital starts a line; a pause before a lowercase word must be longer."""
    key = ["".join(plain(w["word"])) for w in words]
    lower = {k for k, w in zip(key, words) if letters(w["word"])[:1].islower()}
    lines, current = [], []
    for i, word in enumerate(words):
        if current:
            gap = word["start"] - current[-1]["end"]
            cap = capital(word["word"])
            known = key[i] in lower or key[i] in FIRST
            limit = low_pause if low_pause and letters(word["word"])[:1].islower() else pause
            if gap > limit or _ending(current[-1]).endswith((".", "?", "!")) or (cap and (known or gap > cap_pause)):
                lines.append(current)
                current = []
        current.append(word)
    lines.append(current)
    from app.services.lyrics_line_split import _cut_long_line

    return ends_of([p for line in lines for p in _cut_long_line(line)])


GRID = list(product((-0.5, 0, 0.5, 1.0), (0, 0.5, 1.0, 1.5), (0, 0.25, 0.5, 1.0), (6, 8)))


def tune(found_odds) -> tuple:
    from lines_common import score

    return max(GRID, key=lambda g: score([(s, best_lines(o, *g)) for s, o in found_odds])["f1"])


def fit(data, extra=None):
    from sklearn.linear_model import LogisticRegression

    xs, ys = [], []
    for song in data:
        x = song["x"] if extra is None else np.hstack([song["x"], extra[song["id"]]])
        keep = [i for i in range(len(x)) if song["truth"][i] is not None]
        xs.append(x[keep])
        ys += [song["truth"][i] for i in keep]
    return LogisticRegression(C=1.0, max_iter=2000).fit(np.vstack(xs), ys)


def cross_validated(data, extra=None, folds=8):
    """Odds for each song from weights fitted without it; the line-length costs also tuned without it."""
    def x_of(s):
        return s["x"] if extra is None else np.hstack([s["x"], extra[s["id"]]])

    odds = {}
    for f in range(folds):
        model = fit([s for i, s in enumerate(data) if i % folds != f], extra)
        for i, s in enumerate(data):
            if i % folds == f:
                odds[s["id"]] = model.decision_function(x_of(s))
    # Each song's counts for each setting once, then the best setting over the other folds.
    ways = {g: [best_lines(odds[s["id"]], *g) for s in data] for g in GRID}
    counts = {g: np.array([hits(s, e) for s, e in zip(data, ways[g])]) for g in GRID}
    result = []
    for f in range(folds):
        rest = [i for i in range(len(data)) if i % folds != f]
        costs = max(GRID, key=lambda g: f1_of(counts[g][rest].sum(0)))
        result += [(s, ways[costs][i]) for i, s in enumerate(data) if i % folds == f]
    return result, odds


def hits(song, ends) -> tuple[int, int, int]:
    truth = song["truth"]
    return sum(truth[e] is True for e in ends), sum(truth[e] is not None for e in ends), sum(t is True for t in truth)


def f1_of(total) -> float:
    return 2 * total[0] / (total[1] + total[2])


def rules(words, saved) -> list[int]:
    return best_lines(features(words) @ np.array(saved["weights"]) + saved["intercept"], *saved["costs"])


def main() -> None:
    data = songs()
    OUT.mkdir(exist_ok=True)
    show("today", [(s, s["now"]) for s in data])
    tried = []
    for pause, cap_pause, low in product((0.8, 1.25, 2.0), (0.1, 0.2, 0.3, 0.5), (None, 2.0, 3.0, 5.0)):
        ways = [(s, with_capitals(s["words"], pause, cap_pause, low)) for s in data]
        from lines_common import score

        tried.append((score(ways)["f1"], (pause, cap_pause, low), ways))
    f1, simple, ways = max(tried, key=lambda t: t[0])
    show(f"today + capitals {simple}", ways)
    for s in data:
        s["x"] = features(s["words"])
    show("weighted rules, unseen songs", cross_validated(data)[0])
    for drop in (("rhyme",), ("repeat", "same_break", "same_no"), ("not_last", "first"), ("held",), ("cap_sure", "cap_name", "pause_x_cap")):
        full = {s["id"]: s["x"] for s in data}
        for s in data:
            s["x"] = np.delete(full[s["id"]], [NAMES.index(d) for d in drop], axis=1)
        show(f"  without {' '.join(drop)}", cross_validated(data)[0])
        for s in data:
            s["x"] = full[s["id"]]
    model = fit(data)
    _, odds = cross_validated(data)
    costs = tune([(s, odds[s["id"]]) for s in data])
    saved = dict(simple=simple, weights=list(model.coef_[0]), intercept=float(model.intercept_[0]), costs=costs)
    (OUT / "rules.json").write_text(json.dumps(saved))
    print({k: round(v, 2) for k, v in zip(NAMES, saved["weights"])}, round(saved["intercept"], 2), costs)


if __name__ == "__main__":
    main()

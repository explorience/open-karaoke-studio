"""Test on songs the settings weren't tuned on: take repeats out, see what comes back.

Reads the dev database and the stems; writes only results/unseen/.
From backend/, with PYTHONPATH=.:
  venv/bin/python scripts/experiments/missing_lyrics/unseen.py pick
  venv/bin/python scripts/experiments/missing_lyrics/unseen.py transcribe   (GPU; resumes)
  venv/bin/python scripts/experiments/missing_lyrics/unseen.py score [-v]
"""

import gc
import json
import random
import re
import sys
from pathlib import Path

from rapidfuzz import fuzz

HERE = Path(__file__).parent
OUT = HERE / "results/unseen"
LIBRARY = HERE.parents[3] / "karaoke_library"
TUNED_ON = HERE.parents[2] / "reports/missing_lyrics/songs.json"
COUNT = 24
NEAR = 1.5  # seconds off and still on time
PLACE = 4.0  # seconds off and still the same moment in the song


def plain(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9']+", text.lower().replace("’", "'")))


def timed_lines(song) -> list[dict]:
    """The lyrics on screen, each line with when its words are sung."""
    from app.services.lyrics_analysis import parse_lrc_lines

    words: dict[int, list] = {}
    for w in json.loads(song.word_synced_lyrics)["words"]:
        words.setdefault(w["line_index"], []).append(w)
    lines, section = [], True
    for k, line in enumerate(parse_lrc_lines(song.synced_lyrics)):
        if not plain(line["text"]):
            section = True
        elif k in words:
            own = words[k]
            lines.append({
                "text": line["text"].strip(), "start": own[0]["start"], "end": own[-1]["end"],
                "section": section,
            })  # fmt: skip
            section = False
    return lines


def repeated(lines: list[dict], block: int) -> set[int]:
    """Lines in a run of at least `block` lines that was already sung earlier."""
    texts = [plain(line["text"]) for line in lines]
    out: set[int] = set()
    for k in range(len(texts) - block + 1):
        run = texts[k : k + block]
        if any(texts[j : j + block] == run for j in range(k - block + 1)):
            out |= set(range(k, k + block))
    return out


def pick() -> None:
    from app.db.database import get_db_session
    from app.db.models import DbSong

    tuned = {s["id"] for s in json.loads(TUNED_ON.read_text())}
    found, artists = [], set()
    with get_db_session() as session:
        songs = (
            session.query(DbSong)
            .filter(
                DbSong.language == "en",
                DbSong.synced_lyrics.isnot(None),
                DbSong.word_synced_lyrics.isnot(None),
                DbSong.lyrics_from_transcript.isnot(True),
                DbSong.musicbrainz_recording_id.isnot(None),
            )
            .order_by(DbSong.id)
            .all()
        )
        random.Random(12).shuffle(songs)
        for song in songs:
            folder = LIBRARY / song.id
            score = json.loads(song.word_synced_lyrics).get("mean_score") or 0
            if (
                song.id in tuned or song.artist in artists or score < 0.55
                or not (folder / "vocals.mp3").exists() or not (folder / "original.mp3").exists()
            ):  # fmt: skip
                continue
            lines = timed_lines(song)
            if len(lines) < 15 or len(repeated(lines, 2)) < 5:
                continue
            artists.add(song.artist)
            found.append(
                {
                    "id": song.id,
                    "title": song.title,
                    "artist": song.artist,
                    "lines": lines,
                }
            )
            print(song.artist, "-", song.title, len(lines), "lines", len(repeated(lines, 2)),
                  "in repeated parts", round(score, 2))  # fmt: skip
            if len(found) == COUNT:
                break
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "songs.json").write_text(json.dumps(found, indent=1))


def transcribe() -> None:
    import torch
    import whisperx

    torch.cuda.set_per_process_memory_fraction(0.4)  # prod shares this GPU
    import app.services.lyrics_transcription as transcription
    from listen import hear

    transcription.log_lyrics_event = lambda *args, **kwargs: None
    for song in json.loads((OUT / "songs.json").read_text()):
        out = OUT / f"{song['id']}.json"
        if out.exists():
            continue
        result = transcription.transcribe_lyrics_from_vocals(
            LIBRARY / song["id"] / "vocals.mp3", language="en"
        )
        if not result:
            print("NO TRANSCRIPT", song["title"], flush=True)
            continue
        gc.collect()
        torch.cuda.empty_cache()
        model, meta = whisperx.load_align_model(language_code="en", device="cuda")
        hear(song["id"], model, meta, "cuda")
        del model
        gc.collect()
        torch.cuda.empty_cache()
        out.write_text(json.dumps(result["alignment"]["words"]))
        print(
            "DONE",
            song["title"],
            len(result["alignment"]["words"]),
            "words",
            flush=True,
        )


def same(a: dict, b: dict) -> bool:
    return fuzz.ratio(plain(a["text"]), plain(b.get("full_text", b["text"]))) >= 85


def pair_up(truth: list[dict], shown: list[dict]) -> dict[int, int]:
    """truth line -> shown line with the same words, nearest first, each used once."""
    near = sorted(
        (abs(t["start"] - s["start"]), a, b)
        for a, t in enumerate(truth)
        for b, s in enumerate(shown)
        if abs(t["start"] - s["start"]) <= PLACE and same(t, s)
    )
    pairs: dict[int, int] = {}
    for _, a, b in near:
        if a not in pairs and b not in pairs.values():
            pairs[a] = b
    return pairs


def screen_share(item: dict, lines: list[dict]) -> float:
    """How much of the item's time already has a line on screen."""
    taken = sum(
        max(0.0, min(item["end"], x["end"]) - max(item["start"], x["start"]))
        for x in lines
    )
    return taken / max(item["end"] - item["start"], 0.1)


def score(verbose: bool) -> None:
    from fill import fill_song

    everything = {}
    for name, block in (("nothing", 0), ("repeated parts", 2), ("every repeat", 1)):
        total: dict[str, int] = {}
        print(f"\n=== Taken out: {name}")
        results = []
        for song in json.loads((OUT / "songs.json").read_text()):
            truth = [
                {**t, "end": min(t["end"], t["start"] + 12)} for t in song["lines"]
            ]
            gone = repeated(truth, block) if block else set()
            kept = [t for k, t in enumerate(truth) if k not in gone]
            page = "\n".join(("\n" if t["section"] else "") + t["text"] for t in kept)
            words = json.loads((OUT / f"{song['id']}.json").read_text())
            result = fill_song({**song, "web_lyrics": page, "transcript_words": words})
            shown = [i for i in result["lines"] if i["kind"] in ("page", "repeat")]
            pairs = pair_up(truth, shown)
            n = {
                "taken": len(gone),
                "back": sum(k in pairs for k in gone),
                "back_on_time": sum(
                    k in pairs
                    and abs(truth[k]["start"] - shown[pairs[k]]["start"]) <= NEAR
                    for k in gone
                ),
                "kept": len(kept),
                "kept_found": sum(
                    k in pairs for k in range(len(truth)) if k not in gone
                ),
            }
            # As the app would use it: the lyrics stay, lines go only in the gaps.
            used_by_kept = {b for a, b in pairs.items() if a not in gone}
            right = {b for a, b in pairs.items() if a in gone}
            added = []
            for b, item in enumerate(shown):
                if b in used_by_kept or screen_share(item, kept) > 0.3:
                    continue
                over = [
                    t["text"]
                    for t in truth
                    if t["start"] < item["end"] and t["end"] > item["start"]
                ]
                item["verdict"] = (
                    "right" if b in right else "other line" if over else "no line there"
                )
                item["lyrics_there"] = over
                added.append(item)
            for verdict in ("right", "other line", "no line there"):
                n["gap: " + verdict] = sum(i["verdict"] == verdict for i in added)
            for key, value in n.items():
                total[key] = total.get(key, 0) + value
            print(
                f"{song['artist'][:18]:18} {song['title'][:24]:24}",
                *(f"{k} {v:<3}" for k, v in n.items()),
            )
            if verbose:
                for i in added:
                    if i["verdict"] != "right":
                        print(f"     {i['verdict'].upper()} {i['start']:6.1f}-{i['end']:.1f} {i['text'][:60]!r} sound {i.get('sound')} fit {i['fit']}"
                              f" heard {i.get('heard', 'AUDIO')[:60]!r} lyrics there {[t[:40] for t in i['lyrics_there']]}")  # fmt: skip
            results.append(
                {
                    "id": song["id"],
                    "title": song["title"],
                    "artist": song["artist"],
                    "numbers": n,
                    "added": added,
                    "truth": truth,
                }
            )
        print("TOTAL", total)
        everything[name] = results
    (OUT / "filled.json").write_text(json.dumps(everything, indent=1))
    # For page.py: what it adds to the lyrics as they are today, between their own lines.
    today = [
        {
            "id": r["id"],
            "title": f"{r['title']}, {r['artist']}",
            "lines": sorted(
                [{**t, "kind": "page"} for t in r["truth"]]
                + [{**i, "kind": "repeat"} for i in r["added"]],
                key=lambda i: i["start"],
            ),
        }
        for r in everything["nothing"]
        if r["added"]
    ]
    (OUT / "today.json").write_text(json.dumps(today, indent=1))


if __name__ == "__main__":
    {"pick": pick, "transcribe": transcribe, "score": lambda: score("-v" in sys.argv)}[
        sys.argv[1]
    ]()

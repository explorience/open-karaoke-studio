"""Step 3: results/listen.html, one file with every filled moment and its audio.

From backend/: venv/bin/python scripts/experiments/missing_lyrics/page.py [unseen/today.json]
"""

import base64
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).parent
LIBRARY = HERE.parents[3] / "karaoke_library"
FIRST = ["Elizabeth", "The Gardener"]
BEFORE, AFTER = 2.5, 1.5  # seconds of song around each moment


def moments(song: dict) -> list[dict]:
    """Neighbouring filled lines of one kind are heard together, up to 20 seconds."""
    runs: list[list[int]] = []
    items = song["lines"]
    for k, item in enumerate(items):
        if item["kind"] == "page":
            continue
        run = runs[-1] if runs else None
        if (
            run
            and item["kind"] == "repeat" == items[k - 1]["kind"]
            and item["start"] - items[k - 1]["end"] < 4
            and item["end"] - items[run[0]]["start"] < 20
        ):
            run.append(k)
        else:
            runs.append([k])
    found = []
    for run in runs:
        start = max(0.0, items[run[0]]["start"] - BEFORE)
        end = max(items[k]["end"] for k in run) + AFTER
        shown = [k for k in (run[0] - 1, *run, run[-1] + 1) if 0 <= k < len(items)]
        found.append({
            "key": f"{song['id'][:8]}@{items[run[0]]['start']:.1f}",
            "song": song["title"].split(" (")[0], "id": song["id"],
            "kind": items[run[0]]["kind"], "start": start, "end": end,
            "lines": [
                {"text": items[k]["text"], "start": items[k]["start"] - start,
                 "end": items[k]["end"] - start, "filled": k in run,
                 "heard": items[k].get("heard", ""), "audio": items[k].get("from_audio", False)}
                for k in shown if items[k]["text"] or k in run
            ],
        })  # fmt: skip
    return found


def clip(moment: dict, stems: list[str]) -> str:
    folder = LIBRARY / moment["id"]
    length = moment["end"] - moment["start"]
    command = ["ffmpeg", "-v", "error"]
    paths = [folder / s for s in stems if (folder / s).exists()]
    for path in paths:
        command += [
            "-ss",
            f"{moment['start']:.2f}",
            "-t",
            f"{length:.2f}",
            "-i",
            str(path),
        ]
    if len(paths) > 1:
        command += ["-filter_complex", f"amix=inputs={len(paths)}:normalize=0"]
    command += ["-ac", "1", "-b:a", "64k", "-f", "mp3", "-"]
    audio = subprocess.run(command, check=True, capture_output=True).stdout
    return "data:audio/mpeg;base64," + base64.b64encode(audio).decode()


def main() -> None:
    source = sys.argv[1] if len(sys.argv) > 1 else "filled.json"
    songs = json.loads((HERE / "results" / source).read_text())
    songs.sort(key=lambda s: FIRST.index(s["title"]) if s["title"] in FIRST else 9)
    every = [m for song in songs for m in moments(song)]
    with ThreadPoolExecutor(8) as pool:
        full = list(pool.map(lambda m: clip(m, ["original.mp3"]), every))
        vocals = list(
            pool.map(lambda m: clip(m, ["vocals.mp3", "backing_vocals.mp3"]), every)
        )
    for moment, a, b in zip(every, full, vocals):
        moment["full"], moment["vocals"] = a, b
    data = json.dumps(every).replace("</", "<\\/")
    out = HERE / "results/listen.html"
    out.write_text((HERE / "page.html").read_text().replace("/*DATA*/[]", data))
    kinds = {
        k: sum(m["kind"] == k for m in every) for k in ("repeat", "guess", "blank")
    }
    print(len(every), "moments", kinds, round(out.stat().st_size / 1e6, 1), "MB", out)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Ask an LLM to fix AI lyrics. Talks to any OpenAI-compatible server; caches every answer.

    python fix.py probe|one|turbo|three|lines --url http://127.0.0.1:8095 --model NAME --tag qwen4-low
        [--think off|low|high] [--limit N] [--only dev|test]

probe: does the model know the song by heart?   one: fix Whisper small's transcript alone.
turbo: fix turbo's alone. three: fix turbo's with small and Qwen ASR beside it. lines: new line breaks, same words.
"""

import argparse
import json
import re
from pathlib import Path
from time import perf_counter

import prod_quiet
import requests

RESULTS = Path(__file__).resolve().parent / "results"
DEV_SONGS = 6  # the first known songs are for writing the prompt, not for scoring
GAP_WORDS = 3  # the other Whisper heard this many words where the base heard nothing
BASE = dict(one="small", turbo="turbo", three="turbo")  # the transcript each task edits

RULES = """You correct automatic transcripts of sung lyrics for a karaoke screen.

Speech recognition misheard some words. Change a line only when you are confident the new words are what is sung: they must sound very close to what was heard AND make clearly better sense in the song. Use the rest of the song: choruses repeat, lines rhyme, the title is often sung.

- Most lines are right. Leave a line alone when you're unsure, even if it's odd. Lyrics are often odd.
- This may be a cover, a parody or a live version. Never swap in lyrics you remember; go by what was heard.
- Keep slang, dropped letters, repeats and filler (oh, yeah) as heard. Don't change punctuation, spelling style or grammar only.
- Don't move words between lines.
"""
ONE = RULES + """
Each line is: number | heard"""
THREE = RULES + """
Three recognisers heard the same singing. Each block has a number and what A and B heard at that time. A is what's on screen now and is usually more accurate than B. C heard the whole song too, about as accurately as A; its text is at the end, in order, with no times.
- Where B or C heard something that fits better, use it. Where two agree against A, they're usually right.
- Words near the edge of a line can fall in B's neighbouring block: don't repeat them.
- "-" for A means A heard nothing there: give the text only if C has nearly the same words at that point of the song."""
ANSWER = """

Answer with only a JSON array of the lines to change, with the whole new line: [{"line": 12, "text": "..."}]. Answer [] if nothing should change."""
LINES = """You split sung lyrics into lines for a karaoke screen.

Put each sung phrase on its own line, the way a lyrics sheet would: break where a phrase, rhyme or sentence ends, usually 3 to 10 words. Repeats of a phrase each get their own line. " / " marks a pause in the singing, which is often but not always a line end.

Never add, remove, reorder or change a word. Don't output " / ". Answer with only the lines."""


def load(kind: str, song_id: str) -> dict:
    return json.loads((RESULTS / kind / f"{song_id}.json").read_text())


def plain(text: str) -> list[str]:
    text = text.lower().replace("’", "'").replace("'", "").replace("-", " ")
    return re.sub(r"[^\w\s]", " ", text).split()


def song_lines(song_id: str, base: str) -> list[dict]:
    """The base transcript's lines, what the other Whisper heard meanwhile, and gaps only it filled."""
    other = load("small" if base == "turbo" else "turbo", song_id)["words"]
    lines: list[dict] = []
    for word in load(base, song_id)["words"]:
        if not lines or lines[-1]["index"] != word["line_index"]:
            lines.append(dict(index=word["line_index"], start=word["start"], a=[]))
        lines[-1]["a"].append(word["word"])
        lines[-1]["end"] = word["end"]
    gaps, edge = [], 0.0
    for line in [*lines, dict(start=1e9, end=1e9)]:
        extra = [w for w in other if edge + 0.5 < w["start"] < line["start"] - 0.5]
        if len(extra) >= GAP_WORDS:
            gaps.append(dict(start=extra[0]["start"], end=extra[-1]["end"], a=[]))
        edge = line["end"]
    lines = sorted(lines + gaps, key=lambda line: line["start"])
    for i, line in enumerate(lines):
        until = lines[i + 1]["start"] if i + 1 < len(lines) else 1e9
        since = line["start"] if i else -1.0
        line["b"] = " ".join(w["word"] for w in other if since - 0.25 <= w["start"] < until - 0.25)
        line["a"] = " ".join(line["a"])
    return lines


def prompt(task: str, song: dict) -> tuple[str, str]:
    about = f"Song: {song['title']} by {song['artist']}\n\n"
    if task == "probe":
        start = [t for t in (re.sub(r"\[[^\]]*\]", "", x).strip() for x in song["lyrics"].splitlines()) if t]
        return (
            "Continue the song lyrics from memory. Answer with only the next six lines. If you don't know the song, answer: unknown",
            about + "\n".join(start[:2]),
        )
    if task == "lines":
        words = load("small", song["id"])["words"]
        text = ""
        for word, after in zip(words, [*words[1:], None]):
            text += word["word"] + (" / " if after and after["start"] - word["end"] > 0.35 else " ")
        return LINES, about + text
    lines = song_lines(song["id"], BASE[task])
    if task != "three":
        shown = [f"{i} | {line['a']}" for i, line in enumerate(lines) if line["a"]]
        return ONE + ANSWER, about + "\n".join(shown)
    shown = [
        f"{i}\n  A: {line['a'] or '-'}\n  B: {line['b'] or '-'}" for i, line in enumerate(lines)
    ]
    heard = " ".join(load("qwen_text", song["id"]))
    return THREE + ANSWER, about + "\n".join(shown) + f"\n\nC: {heard}"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("task", choices=("probe", "one", "turbo", "three", "lines"))
    parser.add_argument("--url", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--think", default="off")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--only", choices=("dev", "test"))
    args = parser.parse_args()

    songs = json.loads((RESULTS / "songs.json").read_text())
    known = [s for s in songs if s["group"] == "known"]
    if args.only == "dev":
        songs = known[:DEV_SONGS]
    elif args.only == "test":
        songs = [s for s in songs if s not in known[:DEV_SONGS]]
    if args.task == "probe":
        songs = [s for s in songs if s["lyrics"]]
    out = RESULTS / "llm" / args.tag / args.task
    out.mkdir(parents=True, exist_ok=True)
    for song in songs[: args.limit]:
        path = out / f"{song['id']}.json"
        if path.exists():
            continue
        prod_quiet.wait()
        system, user = prompt(args.task, song)
        body = dict(
            model=args.model,
            messages=[dict(role="system", content=system), dict(role="user", content=user)],
            temperature=0.2 if args.think == "off" else 0.6,
            top_p=0.9,
            max_tokens=3000 if args.think == "off" else 12000,
        )
        if args.think == "off":
            body["chat_template_kwargs"] = dict(enable_thinking=False)
        else:
            body["reasoning_effort"] = args.think
        started = perf_counter()
        reply = requests.post(f"{args.url}/v1/chat/completions", json=body, timeout=900)
        if not reply.ok:
            raise SystemExit(f"{reply.status_code}: {reply.text[:500]}")
        got = reply.json()
        choice = got["choices"][0]
        result = dict(
            text=choice["message"].get("content") or "",
            finish=choice["finish_reason"],
            seconds=round(perf_counter() - started, 1),
            usage=got.get("usage"),
        )
        path.write_text(json.dumps(result))
        print(args.tag, args.task, song["title"], result["seconds"], result["finish"], (got.get("usage") or {}).get("completion_tokens"), flush=True)


if __name__ == "__main__":
    main()

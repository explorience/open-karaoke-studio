#!/usr/bin/env python3
"""Ask local LLMs where the lines break. Starts and stops its own llama-server; caches every answer.

    python lines_llm.py MODEL[,MODEL] WAY[,WAY] [--cpu] [--songs songs.json|songs_new.json|target] [--limit N]

Ways: rewrite   write the lyrics out again in lines (a changed word means today's lines)
      locked    the same, but a grammar only allows the original words, split by a space or a line break
      lockedsec locked, with each pause's length instead of a pause mark
      numbers   every word is numbered; answer with the numbers that end a line
      points    only the likely breaks are numbered; answer with the ones to keep
      pointssec points, with each pause's length
"""

import argparse
import datetime
import json
import math
import os
import re
import subprocess
import threading
import time
from difflib import SequenceMatcher
from time import perf_counter

import prod_quiet
import requests
from lines_common import RESULTS, _ending, ends_of, letters, plain, rows, songs
from app.services.lyrics_line_split import _cut_long_line

GGUF = "/mnt/m2-data/AI_Stuff/gguf_models/"
MODELS = {  # file, extra flags on the GPU
    "qwen3.5-0.8b": ("qwen3.5-0.8b/Qwen3.5-0.8B-Q8_0.gguf", []),
    "minicpm5-2b": ("minicpm5-2b/MiniCPM5-2B-Q8_0.gguf", []),
    "qwen3.5-4b": ("qwen3.5-4b/Qwen3.5-4B-UD-Q4_K_XL.gguf", []),
    "gemma-4-e4b": ("gemma-4-e4b/gemma-4-E4B-it-qat-UD-Q4_K_XL.gguf", []),
    "qwen3.5-9b": ("qwen3.5-9b/Qwen3.5-9B-UD-Q4_K_XL.gguf", ["-ngl", "12"]),
    "qwen4-35b": ("", []),  # runs in Strata: this llama.cpp build can't load it
}
PORT = 8097
URL = f"http://127.0.0.1:{PORT}"
MIN_FREE_MIB = 4096
CONTEXT = 8192

TASK = """You split sung lyrics into lines for a karaoke screen.

Put each sung phrase on its own line, the way a lyrics sheet would: break where a phrase, rhyme or sentence ends, usually 3 to 10 words. Repeats of a phrase each get their own line. The text came from speech recognition: a capital letter in the middle of a sentence often marks the start of a line. {pause}

"""
MARK = '" / " marks a pause in the singing, which is often but not always a line end.'
SECONDS = "A number in brackets, like (0.8), is a pause in the singing, in seconds. A long pause is often but not always a line end."
COPY = "Never add, remove, reorder or change a word. Leave out the {what}. Answer with only the lines."
NUMBERS = "Every word has its number in front. Answer with only the numbers of the words that END a line, in order, separated by commas."
POINTS = "Each possible line break has a number in square brackets, like [7]. Answer with only the numbers where a new line should start, in order, separated by commas. Leave out the others."


def gap(words, i) -> float:
    return words[i + 1]["start"] - words[i]["end"]


def points(words) -> list[int]:
    return [
        i for i in range(len(words) - 1)
        if gap(words, i) > 0.15 or _ending(words[i]).endswith((",", ";", ":", ".", "?", "!")) or letters(words[i + 1]["word"])[:1].isupper()
    ]


def ask(way: str, song: dict) -> dict:
    words, n = song["words"], len(song["words"])
    sec = way.endswith("sec")
    pauses = {i: f"({gap(words, i):.1f})" if sec else "/" for i in range(n - 1) if gap(words, i) > 0.35}
    extra = {}
    if way == "numbers":
        system = TASK.format(pause=MARK) + NUMBERS
        shown = " ".join(f"{i + 1}:{w['word']}" + (" /" if i in pauses else "") for i, w in enumerate(words))
        extra = dict(grammar='root ::= [0-9]+ (", " [0-9]+)*', max_tokens=1800)
    elif way.startswith("points"):
        at = {p: k + 1 for k, p in enumerate(points(words))}
        system = TASK.format(pause=SECONDS if sec else MARK) + POINTS
        shown = " ".join(w["word"] + (f" {pauses[i]}" if i in pauses else "") + (f" [{at[i]}]" if i in at else "") for i, w in enumerate(words))
        extra = dict(grammar='root ::= [0-9]+ (", " [0-9]+)*', max_tokens=1800)
    else:
        system = TASK.format(pause=SECONDS if sec else MARK) + COPY.format(what="numbers in brackets" if sec else '" / " marks')
        shown = " ".join(w["word"] + (f" {pauses[i]}" if i in pauses else "") for i, w in enumerate(words))
        extra = dict(max_tokens=4000)
        if way.startswith("locked"):
            grammar = " s ".join(json.dumps(w["word"], ensure_ascii=False) for w in words)
            extra |= dict(grammar=f'root ::= {grammar}\ns ::= " " | "\\n"', logprobs=True, top_logprobs=20)
    user = f"Song: {song['title']} by {song['artist']}\n\n{shown}"
    return dict(
        messages=[dict(role="system", content=system), dict(role="user", content=user)],
        temperature=0, chat_template_kwargs=dict(enable_thinking=False), **extra,
    )


def break_odds(words, tokens) -> list[float]:
    """How likely the model found a line break after each word, as log odds."""
    text, starts = "", []
    for t in tokens:
        starts.append(len(text))
        text += t["token"]
    out, at, k = [], 0, 0
    for w in words[:-1]:
        g = at + len(w["word"])  # where the space or line break is
        stay = 1.0
        while k < len(tokens) and starts[k] <= g:
            o = starts[k]
            if o >= at:
                stop = text[o:g] + "\n"
                brk = go = 0.0
                for alt in tokens[k]["top_logprobs"]:
                    a, p = alt["token"], math.exp(alt["logprob"])
                    if a.startswith(stop):
                        brk += p
                    elif a and (text[o:g] + " ").startswith(a) or a.startswith(text[o:g] + " "):
                        go += p
                if brk + go:
                    stay *= 1 - brk / (brk + go)
            k += 1
        p = min(max(1 - stay, 1e-4), 1 - 1e-4)
        out.append(math.log(p / (1 - p)))
        at = g + 1
    return out


def copied_ends(words, got: str) -> list[int]:
    """A rewrite's line ends put on the original words, even where it changed some of them.
    Where the word at a line's end was changed, the break goes after the last word that matches."""
    mine = [(p, i) for i, w in enumerate(words) for p in plain(w["word"])]
    lines = [x for line in got.splitlines() if (x := plain(line))]
    theirs, stops = sum(lines, []), ends_of(lines)
    at = {}
    for a, b, size in SequenceMatcher(None, [p for p, _ in mine], theirs, autojunk=False).get_matching_blocks():
        at |= {b + k: mine[a + k][1] for k in range(size)}
    out = set()
    for first, stop in zip([0, *(s + 1 for s in stops)], stops):
        before = next((at[k] + stop - k for k in range(stop, first - 1, -1) if k in at), None)
        after = at.get(stop + 1)
        if after:
            out.add(after - 1)
        elif before is not None:
            out.add(min(before, len(words) - 1))
    return sorted(out)


def ends_from(way: str, song: dict, answer: dict, copy: bool = False) -> tuple[list[int], bool]:
    """The line ends in an answer, and whether it was usable. Lines over 12 words are cut as the app does."""
    words, got = song["words"], answer["text"]
    if way == "numbers" or way.startswith("points"):
        at = points(words) if way.startswith("points") else range(len(words))
        ends = [at[int(k) - 1] for k in re.findall(r"\d+", got) if 0 < int(k) <= len(at)]
        usable = answer["finish"] == "stop" and len(ends) > 1
    else:
        lines = [x for line in got.splitlines() if (x := plain(line))]
        usable = sum(lines, []) == [p for w in words for p in plain(w["word"])]
        ends = []
        if usable:
            stops, token = set(ends_of(lines)), 0
            for i, w in enumerate(words):
                token += len(plain(w["word"]))
                if plain(w["word"]) and token - 1 in stops:
                    ends.append(i)
        elif copy:
            ends, usable = copied_ends(words, got), True
    if not usable:
        return song["now"], False
    return ends_of([p for line in rows(words, ends) for p in _cut_long_line(line)]), True


def gpu_free() -> int:
    out = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"], capture_output=True, text=True, check=True)
    return int(out.stdout)


def other_jobs(own: int | None) -> list[str]:
    """GPU processes over 1 GB that aren't this server: another experiment, or a song being added."""
    apps = subprocess.run(["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"], capture_output=True, text=True).stdout
    def autocomplete(pid: str) -> bool:  # the editor's model mostly sits idle, so it can stay
        try:
            return "coder-fim" in open(f"/proc/{pid}/cmdline").read()
        except OSError:
            return False

    big = [x.split(",")[0] for x in apps.splitlines() if int(x.split(",")[1]) > 1024]
    return [pid for pid in big if pid != str(own) and not autocomplete(pid)]


class Server:
    def __init__(self, model: str, cpu: bool):
        self.file, self.flags = MODELS[model]
        self.cpu, self.process, self.low, self.peak = cpu, None, 10**6, {}

    def start(self) -> None:
        if self.process:
            return
        cmd = ["/mnt/m2-data/AI_Stuff/llama.cpp/build/bin/llama-server", "-m", GGUF + self.file, "--port", str(PORT), "--host", "127.0.0.1",
               "-c", str(CONTEXT), "-np", "1", "-t", "6", "--jinja", "--no-webui", "-fa", "on", "-cram", "0", "--fit", "off"]
        env = None
        if self.cpu:
            env = {**os.environ, "CUDA_VISIBLE_DEVICES": ""}
        else:
            cmd += ["-ngl", "99", *self.flags]
        self.log = open(RESULTS / "lines" / "server.log", "w")
        self.process = subprocess.Popen(cmd, stdout=self.log, stderr=self.log, env=env)
        threading.Thread(target=self.watch, args=(self.process,), daemon=True).start()
        for _ in range(600):
            if self.process is None or self.process.poll() is not None:
                raise SystemExit("the server stopped: see results/lines/server.log")
            try:
                if requests.get(f"{URL}/health", timeout=2).ok:
                    return
            except requests.RequestException:
                pass
            time.sleep(0.5)
        raise SystemExit("the server never got ready")

    def watch(self, process) -> None:
        """Stops the server if it leaves less than 4 GB of the card free; records its memory."""
        while process.poll() is None:
            if not self.cpu and (free := gpu_free()) < MIN_FREE_MIB:
                print(f"only {free} MiB free on the GPU: stopping the server", flush=True)
                process.kill()
                return
            apps = subprocess.run(["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"], capture_output=True, text=True).stdout
            used = [int(x.split(",")[1]) for x in apps.splitlines() if x.split(",")[0] == str(process.pid)]
            try:
                status = open(f"/proc/{process.pid}/status").read()
            except OSError:
                return
            ram = int(re.search(r"VmRSS:\s+(\d+)", status).group(1)) // 1024 if "VmRSS" in status else 0
            for key, value in (("gpu_mib", sum(used)), ("ram_mib", ram)):
                self.peak[key] = max(self.peak.get(key, 0), value)
            time.sleep(1)

    def stop(self) -> None:
        if self.process:
            self.process.terminate()
            self.process.wait(30)
            self.process = None


class Strata(Server):
    """Qwen4-35B. Strata has no grammars, so its ways are rewrite, rewritesec, numbers and points."""

    STRATA = os.path.expanduser("~/.local/bin/strata")
    LAUNCH = ("launch --family qwen4-35b-a3b --model ud-q4_k_xl --model-path /mnt/m2-data/AI_Stuff/gguf_models/qwen4-35b-a3b --context 16384 --effort off "
              "--mtp off --vision off --parallel 1 --tune skip --access local --port 8095 --set vram-reserve-mib=6000 --set prefill=512 --no-tui --yes").split()

    def start(self) -> None:
        if self.process:
            return
        done = subprocess.run([self.STRATA, *self.LAUNCH], capture_output=True, text=True, timeout=900)
        engine = subprocess.run(["pgrep", "-f", "^[^ ]*/q4_lite/engine/[^ ]*/strata "], capture_output=True, text=True).stdout.split()
        if done.returncode or not engine:
            subprocess.run([self.STRATA, "launch", "--stop"], capture_output=True, timeout=120)
            raise SystemExit(f"the server didn't start: {(done.stdout + done.stderr)[-800:]}")
        self.process = Engine(int(engine[-1]), self)
        threading.Thread(target=self.watch, args=(self.process,), daemon=True).start()

    def stop(self) -> None:
        if self.process:
            subprocess.run([self.STRATA, "launch", "--stop"], capture_output=True, timeout=120)
            self.process = None


class Engine:
    """Strata's engine process, with the two calls Server.watch makes."""

    def __init__(self, pid: int, server: Strata):
        self.pid, self.server = pid, server

    def poll(self):
        return None if os.path.exists(f"/proc/{self.pid}") else 0

    def kill(self) -> None:
        self.server.stop()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("models")
    parser.add_argument("ways")
    parser.add_argument("--cpu", action="store_true")
    parser.add_argument("--songs", default="songs.json")
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    data = songs("songs.json", "target") if args.songs == "target" else songs(args.songs)
    for model in args.models.split(","):
        strata = model == "qwen4-35b"
        server = (Strata if strata else Server)(model, args.cpu)
        try:
            for way in args.ways.split(","):
                out = RESULTS / "lines" / f"{model}{'-cpu' if args.cpu else ''}" / way
                out.mkdir(parents=True, exist_ok=True)
                for song in data[: args.limit]:
                    path = out / f"{song['id']}.json"
                    if path.exists():
                        continue
                    if datetime.date.today() == datetime.date(2026, 12, 10):
                        raise SystemExit("cafe night: not running")
                    while prod_quiet.wait(server.stop) or (not args.cpu and other_jobs(server.process and server.process.pid)):
                        server.stop()
                        print("another job is on the GPU, waiting", flush=True)
                        time.sleep(10)
                    server.start()
                    started = perf_counter()
                    body = ask(way, song)
                    if strata:
                        body.pop("grammar", None)
                        body["model"] = "qwen4-35b-a3b-ud-q4_k_xl"
                    reply = requests.post(f"{'http://127.0.0.1:8095' if strata else URL}/v1/chat/completions", json=body, timeout=900)
                    if not reply.ok:
                        raise SystemExit(f"{reply.status_code}: {reply.text[:500]}")
                    got = reply.json()
                    choice = got["choices"][0]
                    result = dict(text=choice["message"].get("content") or "", finish=choice["finish_reason"],
                                  seconds=round(perf_counter() - started, 2), timings=got.get("timings"), **server.peak)
                    if way.startswith("locked"):
                        result["odds"] = break_odds(song["words"], choice["logprobs"]["content"])
                    path.write_text(json.dumps(result))
                    print(model, way, song["title"][:30], result["seconds"], result["finish"], ends_from(way, song, result)[1], server.peak, flush=True)
        finally:
            server.stop()


if __name__ == "__main__":
    main()

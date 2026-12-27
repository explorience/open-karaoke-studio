#!/usr/bin/env python3
"""Qwen ASR for the test songs, one model on the GPU at a time (together they need about 8 GB).

Run from backend/: python scripts/experiments/llm_lyrics/transcribe_qwen.py
"""

import gc
import json
from pathlib import Path

import prod_quiet
import torch
import transcribe
from qwen_asr import Qwen3ASRModel, Qwen3ForcedAligner
from qwen_asr.inference.utils import split_audio_into_chunks

from app.services.lyrics_transcription import QWEN_FORCED_ALIGNER
from app.services.lyrics_transcription import load_sung_vocals_16k

CHUNK_SECONDS = 60
OPTIONS = dict(dtype=torch.bfloat16, device_map="cuda:0")
songs = json.loads(transcribe.SONGS.read_text())
text_dir, out_dir = transcribe.RESULTS / "qwen_text", transcribe.RESULTS / "qwen"
text_dir.mkdir(exist_ok=True)
out_dir.mkdir(exist_ok=True)


def each_song(folder: Path, load, work) -> None:
    """Run work(model, song, chunks) for songs not done yet, off the GPU while prod works."""
    model = None

    def unload() -> None:
        nonlocal model
        model = None
        gc.collect()
        torch.cuda.empty_cache()

    for song in songs:
        path = folder / f"{song['id']}.json"
        if path.exists():
            continue
        prod_quiet.wait(unload)
        model = model or load()
        audio = load_sung_vocals_16k(Path(song["vocals"]), alignment_mode="benchmark")
        try:
            result = work(model, song, split_audio_into_chunks(audio, 16000, CHUNK_SECONDS))
        except Exception as exc:
            print("FAILED", song["title"], repr(exc)[:200], flush=True)
        else:
            path.write_text(json.dumps(result))
            print(folder.name, song["title"], round(torch.cuda.max_memory_allocated() / 1e9, 1), "GB", flush=True)
        torch.cuda.empty_cache()
    unload()


def hear(model, song, chunks):
    return [model.transcribe(audio=(wav, 16000), language="English")[0].text for wav, _ in chunks]


def time_words(model, song, chunks):
    words = []
    texts = json.loads((text_dir / f"{song['id']}.json").read_text())
    for (wav, offset), text in zip(chunks, texts):
        if text.strip():
            for w in model.align(audio=(wav, 16000), text=text, language="English")[0]:
                words.append(dict(word=w.text, start=w.start_time + offset, end=w.end_time + offset))
    return dict(words=words)


each_song(
    text_dir,
    lambda: Qwen3ASRModel.from_pretrained(
        "Qwen/Qwen3-ASR-1.7B", max_inference_batch_size=1, max_new_tokens=1024, **OPTIONS
    ),
    hear,
)
each_song(out_dir, lambda: Qwen3ForcedAligner.from_pretrained(QWEN_FORCED_ALIGNER, **OPTIONS), time_words)

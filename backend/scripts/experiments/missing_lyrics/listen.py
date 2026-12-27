"""Step 1: what the alignment model hears, frame by frame, for each test song.

Runs on the CPU (prod shares the GPU). Reads the stems; saves results/<id>.npz only.

From backend/: PYTHONPATH=. venv/bin/python scripts/experiments/missing_lyrics/listen.py
"""

import json
from pathlib import Path

import numpy as np
import torch
import whisperx

from app.services.lyrics_alignment import load_sung_vocals_16k
from app.services.singing_map import measure_singing_map

HERE = Path(__file__).parent
BACKEND = HERE.parents[2]
LIBRARY = BACKEND.parent / "karaoke_library"
SONGS = BACKEND / "reports/missing_lyrics/songs.json"
RATE = 16000
CHUNK, PAD = 20 * RATE, 2 * RATE
HOP = 320  # samples per frame: 50 frames a second


def hear(song_id: str, model, meta, device: str = "cpu") -> None:
    """Save what the alignment model hears, and the singing map, for one song."""
    labels = [c for c, _ in sorted(meta["dictionary"].items(), key=lambda x: x[1])]
    folder = LIBRARY / song_id
    audio = load_sung_vocals_16k(folder / "vocals.mp3", alignment_mode="experiment")
    parts = []
    for start in range(0, len(audio), CHUNK):
        left = min(start, PAD)
        piece = audio[start - left : start + CHUNK + PAD]
        if len(piece) < 800:
            break
        with torch.inference_mode():
            logits, _ = model(torch.from_numpy(piece.copy())[None].to(device))
        frames = torch.log_softmax(logits[0], -1).cpu().numpy()
        size = min(CHUNK, len(audio) - start) // HOP
        parts.append(frames[left // HOP : left // HOP + size])
    np.savez_compressed(
        HERE / "results" / f"{song_id}.npz",
        logp=np.concatenate(parts).astype(np.float32),
        labels=np.array(labels),
        singing=json.dumps(measure_singing_map(folder)),
    )


def main() -> None:
    torch.set_num_threads(8)
    model, meta = whisperx.load_align_model(language_code="en", device="cpu")
    for song in json.loads(SONGS.read_text()):
        if not (HERE / "results" / f"{song['id']}.npz").exists():
            hear(song["id"], model, meta)
            print(song["title"], flush=True)


if __name__ == "__main__":
    main()

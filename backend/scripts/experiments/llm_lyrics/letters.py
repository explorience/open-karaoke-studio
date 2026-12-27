#!/usr/bin/env python3
"""Save what the alignment model hears in each song, for the audio check. GPU, run from backend/."""

import json
from pathlib import Path

import prod_quiet
import transcribe

from app.services.lyrics_alignment import hear_letters, shared_alignment_inputs
from app.services.lyrics_fill import _Heard

out = transcribe.RESULTS / "letters"
out.mkdir(exist_ok=True)
for song in json.loads(transcribe.SONGS.read_text()):
    path = out / f"{song['id']}.json"
    if path.exists():
        continue
    prod_quiet.wait()
    with shared_alignment_inputs():
        heard = _Heard(hear_letters(Path(song["vocals"])))
    path.write_text(json.dumps(dict(at=[float(t) for t in heard._at], text=heard._text)))
    print("letters", song["title"], flush=True)

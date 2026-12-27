#!/usr/bin/env python3
"""Do the app's lyrics checks, tuned on Whisper small, still work with turbo?

Uses the saved transcripts of the known songs and the lyrics now on them. No
GPU, and the database is read-only. Run from backend/:

    python scripts/experiments/llm_lyrics/cutoffs.py
"""

import json
from statistics import mean, median

import transcribe  # noqa: F401  (read-only database, .env and path)
from fix import RESULTS, load

from app.db.database import get_db_session
from app.db.models import DbSong
from app.jobs.lyrics_tasks import MIN_RETIME_MATCH_RATIO
from app.services import lyrics_heard as lh
from app.services.lyrics_retiming import CHUNK_SLACK_SECONDS, lyrics_text_lines, plan_retiming
from app.services.lyrics_web_search import _measure

SHIFTS = (0, 1.5, 3, 10)


def main() -> None:
    known = [s for s in json.loads((transcribe.SONGS).read_text()) if s["group"] == "known"]
    known = [s for s in known if s["title"] != "Elizabeth"]  # its lyrics came from a transcript
    with get_db_session() as session:
        for song in known:
            row = session.get(DbSong, song["id"])
            song["lyrics"] = row.synced_lyrics
            song["shown"] = json.loads(row.word_synced_lyrics)["words"]
    for song in known:
        song["text"] = "\n".join(lyrics_text_lines(song["lyrics"], "synced"))
    print(len(known), "songs")
    per_song: dict = {}
    for model in ("small", "turbo"):
        good = {s: [] for s in SHIFTS}
        own_ratio, other_ratio, errors, anchors = [], [], [], []
        own_fits = other_fits = own_flagged = other_flagged = pairs = 0
        scores, clear = [], []
        for song in known:
            words = load(model, song["id"])["words"]
            heard = lh.clearly_heard(words)
            scores.append(mean(w.get("score") or 0 for w in words))
            clear.append(len(heard))
            for shift in SHIFTS:
                shown = [{**w, "start": w["start"] + shift} for w in song["shown"]]
                good[shift].append(lh.on_time_share(heard, lh.timed_words(shown)))
            lines = song["text"].splitlines()
            plan = plan_retiming(lines, words)
            page = _measure(song["text"], words)
            own_ratio.append(plan["match_ratio"] if plan else 0)
            own_fits += page.fits
            flagged = lh.is_another_song(song["lyrics"], "synced", words)
            own_flagged += flagged
            anchors.append(plan["anchor_count"] / len(lines) if plan else 0)
            first: dict = {}
            for w in song["shown"]:
                first.setdefault(w["line_index"], w["start"])
            starts = [first[i] for i in sorted(first)]
            if plan and len(starts) == len(lines):
                errors += [abs(c["start"] + CHUNK_SLACK_SECONDS - starts[c["first_line"]]) for c in plan["chunks"] if c["start"] > 0]
            per_song.setdefault(song["title"], []).append((good[0][-1], own_ratio[-1], page.covered_share, page.fits, flagged))
            for other in known:
                if other is song:
                    continue
                pairs += 1
                found = _measure(other["text"], words)
                other_ratio.append(found.heard_share)
                other_fits += found.fits
                other_flagged += lh.is_another_song(other["lyrics"], "synced", words)
        print(f"\n== {model}: mean word score {mean(scores):.2f}, clearly heard words per song {mean(clear):.0f}")
        for shift, shares in good.items():
            print(f"lyrics {shift}s late: {median(shares):.0%} on time, {sum(s >= lh.GOOD_SHARE for s in shares)} songs pass as good")
        print(f"right lyrics: {sum(r >= MIN_RETIME_MATCH_RATIO for r in own_ratio)} can be timed (median match {median(own_ratio):.0%}), {own_fits} pass as a web page, {own_flagged} called another song")
        print(f"wrong song ({pairs} pairs): highest match {max(other_ratio):.0%}, {sum(r >= MIN_RETIME_MATCH_RATIO for r in other_ratio)} could be timed, {other_fits} pass as a web page, {other_flagged / pairs:.0%} caught as another song")
        print(f"line times: {mean(anchors):.0%} of lines placed by the transcript, {sum(e > 2 for e in errors)} of {len(errors)} over 2s off, median {median(errors):.2f}s")
    print("\nsmall -> turbo (on time, match, covered, page fits, called another song)")
    for title, (a, b) in per_song.items():
        print(f"{title[:28]:28}", *(f"{x:.2f}" if isinstance(x, float) else int(x) for x in a), " -> ", *(f"{x:.2f}" if isinstance(x, float) else int(x) for x in b))


if __name__ == "__main__":
    main()

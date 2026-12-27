"""
How often does a web search find a song's lyrics, and are they right?

Takes an export of songs and changes nothing in the database. Export them
read-only, songs on AI lyrics and a sample of songs with real ones:

    psql "$DATABASE_URL" -c "copy (select id, title, artist, album, language,
        lyrics_from_transcript, synced_lyrics, word_synced_lyrics from songs
        where word_synced_lyrics is not null) to stdout
        with (format csv, header)" > results/songs.csv

    python measure.py results/songs.csv --others   # no key or GPU needed
    python measure.py results/songs.csv            # needs BRAVE_SEARCH_API_KEY, GPU

--others matches each AI-lyrics song's transcript against the lyrics of other
songs: nothing should fit.

Without it, two groups are searched for on the web (one Brave request each):
every song on AI lyrics, matched with its stored transcript, and --known songs
with real lyrics, transcribed here and matched as if no source had them, to
see whether the web text agrees with the stored lyrics. Every transcript is
also matched against every other song's pages. results/report.html has each
text found next to the transcript, with its site.
"""

import argparse
import csv
import difflib
import html
import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND_DIR = HERE.parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(BACKEND_DIR.parent / ".env")
load_dotenv(BACKEND_DIR / ".env")

from app.config import get_config  # noqa: E402
from app.services import lyrics_web_search as web  # noqa: E402
from app.services.lyrics_analysis import word_tokens  # noqa: E402
from app.services.lyrics_options import SongSearch  # noqa: E402
from app.services.lyrics_retiming import lyrics_text_lines  # noqa: E402

csv.field_size_limit(10**9)


def stored_words(song: dict) -> list[dict]:
    return json.loads(song["word_synced_lyrics"]).get("words") or []


def stored_text(song: dict) -> str:
    return "\n".join(lyrics_text_lines(song["synced_lyrics"], "synced"))


def name(song: dict) -> str:
    return f"{song['artist']} - {song['title']}"


def agreement(a: str, b: str) -> float:
    """Share of two texts' words that match in order."""
    return difflib.SequenceMatcher(
        None, word_tokens(a), word_tokens(b), autojunk=False
    ).ratio()


def measure_others(transcribed: list[dict], known: list[dict]) -> None:
    results = []
    for song in transcribed:
        for other in known:
            lyrics = "<br>".join(map(html.escape, stored_text(other).splitlines()))
            page = web.Page("other", f"<div>{lyrics}</div>".encode(), "utf-8")
            found = web.extract_lyrics(page, stored_words(song))
            if found:
                results.append((found, song, other))
    results.sort(key=lambda r: r[0].match, reverse=True)
    pairs = len(transcribed) * len(known)
    print(f"{pairs} pairs of different songs, {len(results)} about the same length")
    print(f"fits: {sum(found.fits for found, _, _ in results)}. Closest:")
    for found, song, other in results[:12]:
        print(
            f"  heard {found.heard_share:.2f} covered {found.covered_share:.2f}"
            f"  {name(song)}  <->  {name(other)}"
        )


def transcribe(song: dict) -> list[dict]:
    from app.services.lyrics_transcription import transcribe_lyrics_from_vocals

    vocals = Path(get_config().BASE_LIBRARY_DIR) / song["id"] / "vocals.mp3"
    if not vocals.exists():
        return []
    result = transcribe_lyrics_from_vocals(vocals, language=song["language"] or "en")
    return [dict(word) for word in result["alignment"]["words"]] if result else []


def measure_web(transcribed: list[dict], known: list[dict]) -> None:
    if not web.brave_api_key():
        sys.exit("BRAVE_SEARCH_API_KEY isn't set")
    rows = []
    for song in [*transcribed, *known]:
        is_known = song in known
        words = transcribe(song) if is_known else stored_words(song)
        query = SongSearch(song["id"], song["title"], song["artist"], song["album"])
        urls = web.search_pages(query)
        pages = web.fetch_pages(urls)
        found = [
            (lyrics, page.site)
            for page in pages
            if (lyrics := web.extract_lyrics(page, words, song["title"]))
        ]
        found.sort(key=lambda f: (f[0].fits, f[0].match), reverse=True)
        best, site = found[0] if found else (None, "")
        agrees = agreement(best.text, stored_text(song)) if best and is_known else None
        rows.append((song, is_known, words, pages, best, site, agrees))
        shares = (
            f"heard {best.heard_share:.2f} covered {best.covered_share:.2f} {site}"
            if best
            else "nothing"
        )
        print(
            f"{'FITS' if best and best.fits else '    '} {name(song)}:"
            f" {len(pages)}/{len(urls)} pages, {shares}"
            + (f", agrees {agrees:.2f}" if agrees is not None else "")
        )

    for label, group in (("AI lyrics", False), ("known lyrics", True)):
        of_group = [row for row in rows if row[1] == group]
        fits = sum(bool(row[4] and row[4].fits) for row in of_group)
        print(f"{label}: found for {fits} of {len(of_group)}")

    wrong = []
    for song, _, words, *_ in rows:
        for other, _, _, pages, *_ in rows:
            if other is song:
                continue
            for page in pages:
                lyrics = web.extract_lyrics(page, words)
                if lyrics and lyrics.fits:
                    wrong.append(f"{name(song)} on a page for {name(other)}")
    print(f"fits on another song's page: {len(wrong)}", *wrong, sep="\n  ")
    write_report(rows)


def write_report(rows: list[tuple]) -> None:
    sections = []
    for song, is_known, words, _, best, site, agrees in rows:
        if not best:
            continue
        heard = (
            stored_text(song) if not is_known else " ".join(w["word"] for w in words)
        )
        verdict = "Would be used" if best.fits else "Rejected"
        agreed = f", agrees with stored lyrics {agrees:.0%}" if is_known else ""
        sections.append(
            f"<h2>{html.escape(name(song))}</h2><p>{verdict}. {html.escape(site)}:"
            f" {best.heard_share:.0%} of it heard, {best.covered_share:.0%} of the"
            f" singing covered{agreed}</p><div class=two>"
            f"<div><h3>Found on the web</h3><pre>{html.escape(best.text)}</pre></div>"
            f"<div><h3>AI transcript</h3><pre>{html.escape(heard)}</pre></div></div>"
        )
    path = HERE / "results" / "report.html"
    path.write_text(
        "<!doctype html><meta charset=utf-8><title>Web lyrics</title><style>"
        "body{font:16px system-ui;max-width:1100px;margin:2rem auto;padding:0 1rem}"
        ".two{display:grid;grid-template-columns:1fr 1fr;gap:2rem}"
        "pre{white-space:pre-wrap;font:inherit}</style>" + "".join(sections)
    )
    print(f"Report: {path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Measure web lyrics")
    parser.add_argument("songs", type=Path)
    parser.add_argument("--others", action="store_true")
    parser.add_argument("--known", type=int, default=20)
    args = parser.parse_args()

    with args.songs.open() as file:
        songs = [song for song in csv.DictReader(file) if song["synced_lyrics"]]
    transcribed = [s for s in songs if s["lyrics_from_transcript"] == "t"]
    known = [s for s in songs if s["lyrics_from_transcript"] != "t"]
    random.Random(1).shuffle(known)
    print(f"{len(transcribed)} songs on AI lyrics, {len(known)} with real ones")
    if args.others:
        measure_others(transcribed, known[:300])
    else:
        measure_web(transcribed, known[: args.known])


if __name__ == "__main__":
    main()

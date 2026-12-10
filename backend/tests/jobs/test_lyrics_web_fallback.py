"""The web is searched for lyrics only when a song would get an AI transcript."""

import json
from contextlib import ExitStack
from datetime import datetime, timezone
from unittest.mock import patch

import pytest

from app.db.database import SessionLocal
from app.db.models import LyricsOption, LyricsReport
from app.jobs.lyrics_tasks import align_song_lyrics, prefetch_song_lyrics
from app.services.lyrics_analysis import parse_lrc_lines
from app.services.lyrics_fill import FilledLyrics, SungLine
from app.services.lyrics_options import FoundOption

SONG_ID = "song-web-lyrics"
REAL = ["one two three", "four five six", "seven eight nine", "ten eleven twelve"]
HEARD = ["one two three", "four five six", "seven ate nine", "ten eleven twelve"]
WEB = FoundOption("web", "plain", "\n".join(REAL), provider="band.example")


def _lrc(lines):
    return "\n".join(f"[00:{10 + i * 3:02d}.00]{line}" for i, line in enumerate(lines))


def _alignment(lines, score=0.8):
    words = [
        {
            "word": word,
            "start": 10.0 + index * 3 + position * 0.4,
            "end": 10.3 + index * 3 + position * 0.4,
            "score": score,
            "line_index": index,
        }
        for index, line in enumerate(lines)
        for position, word in enumerate(line.split())
    ]
    return {
        "words": words,
        "instrumental_intervals": [],
        "language": "en",
        "aligned_at": "2026-12-06T00:00:00+00:00",
        "word_count": len(words),
        "line_count": len(lines),
        "mean_score": score,
    }


def _align_lrc(lrc, *_args, **_kwargs):
    return _alignment([line["text"] for line in parse_lrc_lines(lrc)])


TRANSCRIPTION = {
    "plain_lyrics": "\n".join(HEARD),
    "synced_lyrics": _lrc(HEARD),
    "alignment": _alignment(HEARD),
    "asr_provider": "whisperx",
    "asr_model": "small",
}


@pytest.fixture
def song(add_song, library):
    (library / SONG_ID).mkdir()
    (library / SONG_ID / "vocals.mp3").write_bytes(b"fake")

    def _add(**fields):
        add_song(SONG_ID, **{"language": "en", "duration": 60.0, **fields})

    return _add


@pytest.fixture
def transcribed_song(song):
    song(
        synced_lyrics=_lrc(HEARD),
        word_synced_lyrics=json.dumps(_alignment(HEARD)),
        lyrics_from_transcript=True,
    )


def _filled(covered=0.9, lost=()):
    """The page's lines, the first one sung again, and a line of the AI's own."""
    lines = [SungLine(text, 10.0 + i * 3, 12.0 + i * 3) for i, text in enumerate(REAL)]
    lines.append(SungLine(REAL[0], 22.0, 24.0, kind="repeat"))
    lines.append(SungLine("Who knows what", 25.0, 27.0, kind="guess"))
    return FilledLyrics(lines, covered, list(lost))


def _run(
    *,
    web=(),
    key="key",
    sources=(),
    chunks=True,
    task=align_song_lyrics,
    covers=True,
    filled=None,
):
    """Run a lyrics task; returns its result and the web search and ASR mocks."""
    with ExitStack() as stack:

        def mock(target, **kwargs):
            return stack.enter_context(patch(target, **kwargs))

        mock("app.jobs.lyrics_tasks._update_lyrics_alignment_job")
        mock("app.jobs.lyrics_tasks._complete_lyrics_alignment_job")
        mock("app.services.lyrics_web_search.brave_api_key", return_value=key)
        mock("app.services.lyrics_web_search.covers_the_song", return_value=covers)
        mock("app.services.lyrics_alignment.hear_letters")
        mock("app.services.singing_map.measure_singing_map")
        mock("app.services.lyrics_fill.fill_lyrics", return_value=filled)
        mock("app.services.lyrics_option_service.find_options", return_value=sources)
        mock(
            "app.services.lyrics_alignment.align_line_chunks",
            return_value=_alignment(REAL) if chunks else None,
        )
        mock(
            "app.services.lyrics_alignment.align_lyrics_to_vocals",
            side_effect=_align_lrc,
        )
        search = mock(
            "app.services.lyrics_web_search.find_web_lyrics", return_value=list(web)
        )
        asr = mock(
            "app.services.lyrics_transcription.transcribe_lyrics_from_vocals",
            return_value=TRANSCRIPTION,
        )
        return task(SONG_ID), search, asr


def _options():
    with SessionLocal() as session:
        rows = session.query(LyricsOption).filter_by(song_id=SONG_ID)
        return {option.source: option for option in rows}


def _assert_web_lyrics_shown(stored, result):
    assert (result["status"], result["reason"]) == ("retimed", "web_search")
    assert "seven eight nine" in stored.synced_lyrics
    assert stored.word_synced_lyrics
    assert not stored.lyrics_from_transcript
    web = _options()["web"]
    assert stored.lyrics_option_id == web.id
    assert web.provider == "band.example"


def test_web_lyrics_are_timed_and_shown(song, fetch_song):
    song()
    result, search, asr = _run(web=[WEB])
    _assert_web_lyrics_shown(fetch_song(SONG_ID), result)
    search.assert_called_once()
    asr.assert_called_once()


def test_web_lyrics_replace_the_songs_ai_transcript(transcribed_song, fetch_song):
    result, _, asr = _run(web=[WEB])
    _assert_web_lyrics_shown(fetch_song(SONG_ID), result)
    asr.assert_called_once()
    assert "transcript" in _options()


def test_nothing_on_the_web_leaves_the_transcript(song, fetch_song):
    song()
    result, search, asr = _run()
    stored = fetch_song(SONG_ID)
    assert result["source"] == "asr:whisperx"
    assert stored.lyrics_from_transcript
    assert "seven ate nine" in stored.synced_lyrics
    search.assert_called_once()
    asr.assert_called_once()


def test_nothing_on_the_web_keeps_the_songs_own_transcript(
    transcribed_song, fetch_song
):
    _run()
    stored = fetch_song(SONG_ID)
    assert stored.lyrics_from_transcript
    assert "seven ate nine" in stored.synced_lyrics


def test_web_lyrics_that_cant_be_timed_stay_an_option(song, fetch_song):
    song()
    _run(web=[WEB], chunks=False)
    assert fetch_song(SONG_ID).lyrics_from_transcript
    assert _options()["web"].status == "found"


def test_no_search_when_a_source_has_lyrics(song):
    song()
    found = [FoundOption("lrclib", "synced", _lrc(REAL), listed_duration=60.0)]
    _, search, _ = _run(web=[WEB], sources=found)
    search.assert_not_called()


def test_no_search_without_a_key(transcribed_song):
    _, search, asr = _run(web=[WEB], key="")
    search.assert_not_called()
    asr.assert_not_called()


def test_no_search_for_lyrics_a_person_picked(song):
    song(
        synced_lyrics=_lrc(HEARD),
        lyrics_from_transcript=True,
        lyrics_hand_picked_at=datetime.now(timezone.utc),
    )
    _, search, _ = _run(web=[WEB])
    search.assert_not_called()


def test_the_add_time_search_never_uses_the_web(song):
    song()
    _, search, _ = _run(web=[WEB], task=prefetch_song_lyrics)
    search.assert_not_called()


def test_web_lyrics_found_before_are_not_searched_for_again(song, fetch_song):
    song()
    _run(web=[WEB])
    result, search, _ = _run(web=[WEB])
    search.assert_not_called()
    assert result["status"] == "retimed"
    assert fetch_song(SONG_ID).lyrics_option_id == _options()["web"].id


# --- pages that leave out repeats


def _guessed_lines(stored):
    lines = [line["text"] for line in parse_lrc_lines(stored.synced_lyrics)]
    words = json.loads(stored.word_synced_lyrics)["words"]
    return {lines[word["line_index"]] for word in words if word.get("guess")}


def test_a_page_with_gaps_is_filled_in_and_shown(song, fetch_song):
    song()
    result, _, _ = _run(web=[WEB], covers=False, filled=_filled())
    stored = fetch_song(SONG_ID)
    _assert_web_lyrics_shown(stored, result)
    assert stored.synced_lyrics.count("one two three") == 2
    assert _guessed_lines(stored) == {"Who knows what"}
    assert _options()["web"].kind == "synced"


def test_a_page_still_missing_too_much_is_not_an_option(song, fetch_song):
    song()
    _run(web=[WEB], covers=False, filled=_filled(covered=0.5))
    assert fetch_song(SONG_ID).lyrics_from_transcript
    assert "web" not in _options()


@pytest.mark.parametrize("lost, kind", [((), "synced"), (("a line",), "plain")])
def test_a_whole_page_is_filled_in_only_when_it_gains_lines(song, lost, kind):
    song()
    _run(web=[WEB], filled=_filled(lost=lost))
    assert _options()["web"].kind == kind


def test_a_whole_page_is_not_swapped_for_mostly_guesses(song):
    song()
    _run(web=[WEB], filled=_filled(covered=0.45))
    assert _options()["web"].kind == "plain"


def test_a_page_with_gaps_in_another_language_is_not_used(song, fetch_song):
    song(language="fr")
    _run(web=[WEB], covers=False, filled=_filled())
    assert fetch_song(SONG_ID).lyrics_from_transcript
    assert "web" not in _options()


def test_filled_in_lyrics_stay_when_the_song_is_timed_again(
    transcribed_song, fetch_song
):
    _run(web=[WEB], covers=False, filled=_filled())
    assert "transcript" in _options()
    _, search, _ = _run()
    search.assert_not_called()
    stored = fetch_song(SONG_ID)
    assert stored.lyrics_option_id == _options()["web"].id
    assert _guessed_lines(stored) == {"Who knows what"}


def test_a_page_whose_filled_in_lyrics_were_reported_is_left_out(song):
    from app.services.lyrics_retiming import lyrics_words_key

    song()
    _run(web=[WEB], covers=False, filled=_filled())
    with SessionLocal() as session:
        option = session.query(LyricsOption).filter_by(source="web").one()
        session.add(
            LyricsReport(song_id=SONG_ID, kind="words", words_key=option.words_key)
        )
        session.commit()
    _, search, _ = _run(web=[])
    assert lyrics_words_key(WEB.content, "plain") in search.call_args.args[2]

"""The song dicts and the response models that carry them must name the same fields:
a response model drops a key it doesn't declare, without saying so."""

from app.db.models import DbSong
from app.schemas.song import SongResponse, SongSummary

LYRICS = {"plainLyrics", "syncedLyrics", "wordSyncedLyrics"}


def _song(**fields):
    return DbSong(id="s1", title="Title", artist="Artist", **fields)


def test_full_dict_matches_the_response_model():
    assert set(_song().to_dict()) == set(SongResponse.model_fields)


def test_summary_is_the_full_song_without_the_lyrics_text():
    summary = _song(synced_lyrics="[00:01.00]la").to_summary_dict()

    assert set(summary) == set(SongSummary.model_fields)
    assert set(SongResponse.model_fields) - set(summary) == LYRICS


def test_lyrics_type_is_the_best_kind_the_song_has():
    assert _song().lyrics_type is None
    assert _song(plain_lyrics="la").lyrics_type == "plain"
    assert _song(plain_lyrics="la", synced_lyrics="x").lyrics_type == "synced"
    assert (
        _song(synced_lyrics="x", word_synced_lyrics="{}").lyrics_type == "word-synced"
    )

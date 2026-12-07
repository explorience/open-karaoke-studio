"""Comparing lyrics with what was heard, and choosing between copies."""

from app.services.lyrics_alignment import recompute_alignment_line_indices
from app.services.lyrics_heard import (
    Copy,
    better_copies,
    clearly_heard,
    heard_shift,
    is_another_song,
    on_time_share,
    still_no_better,
    timed_words,
    with_every_word,
)
from app.services.lyrics_retiming import plan_retiming


def _words(*pairs, score=0.9):
    return [{"word": w, "start": t, "end": t + 0.3, "score": score} for w, t in pairs]


def _copy(heard, sung=0.7, score=0.6, how="as_found", prior=0.5, source="x"):
    return Copy(
        source=source,
        how=how,
        lrc="",
        alignment={"mean_score": score},
        heard=heard,
        sung=sung,
        prior=prior,
    )


def test_share_counts_words_within_a_second():
    heard = [("hello", 10.0), ("world", 11.0), ("again", 20.0)]
    shown = [("hello", 10.9), ("world", 12.5), ("again", 19.1), ("again", 40.0)]
    assert on_time_share(heard, shown) == 2 / 3
    assert on_time_share([], shown) == 0.0


def test_oohs_and_badly_heard_words_dont_count():
    words = _words(("Ooh,", 1.0), ("yeah", 2.0), ("Don't", 3.0))
    assert timed_words(words) == [("dont", 3.0)]
    assert clearly_heard(_words(("word", 1.0), score=0.2)) == []


def test_a_copy_must_be_clearly_better():
    now = _copy(0.6)
    assert better_copies(now, [_copy(0.68)]) == []
    assert better_copies(now, [_copy(0.72)]) != []
    # Timed from the transcript it's measured against: it needs more.
    assert better_copies(now, [_copy(0.72, how="recording")]) == []
    assert better_copies(now, [_copy(0.78, how="recording")]) != []


def test_a_copy_that_gains_by_adding_words_nobody_sings_is_refused():
    now = _copy(0.6, sung=0.7)
    assert better_copies(now, [_copy(0.9, sung=0.45)]) == []
    assert better_copies(now, [_copy(0.9, score=0.35)]) == []
    assert better_copies(_copy(0.0, sung=0.0), [_copy(0.3)]) == []


def test_written_line_times_win_when_copies_do_about_as_well():
    recording = _copy(0.91, how="recording", source="recording")
    found = _copy(0.9, source="found")
    best = better_copies(_copy(0.1, sung=0.1), [recording, found])
    assert [c.source for c in best] == ["found", "recording"]


def test_shift_follows_the_heard_lines():
    lines = ["red house over there", "blue river running down", "green hill far away"]
    lrc = "\n".join(f"[00:{10 + 5 * i}.00] {line}" for i, line in enumerate(lines))
    heard = _words(
        *(
            (word, 18.0 + 5 * i + 0.4 * j)
            for i, line in enumerate(lines)
            for j, word in enumerate(line.split())
        )
    )
    plan = plan_retiming(lines, heard)
    assert plan is not None
    # 8 s later, less the moment a line starts before its first word.
    assert abs(heard_shift(lrc, plan) - 7.75) <= 0.06
    on_time = plan_retiming(lines, [{**w, "start": w["start"] - 8} for w in heard])
    assert on_time is not None and heard_shift(lrc, on_time) is None


def test_fuller_lyrics_may_lose_a_little_on_the_other_measures():
    few_lines = _copy(0.1, sung=0.85, score=0.8)
    assert better_copies(few_lines, [_copy(0.9, sung=0.65, score=0.66)]) != []
    assert better_copies(_copy(0.53, sung=0.55), [_copy(0.64, sung=0.4)]) == []


def test_an_earlier_check_is_only_repeated_if_the_rule_now_says_otherwise():
    now = {"source": "now", "how": "as_found", "heard": 0.1, "sung": 0.85, "score": 0.8}
    tried = {**now, "source": "lrclib:1", "heard": 0.9, "sung": 0.65, "score": 0.66}
    layer = {"outcome": "no_better", "now": now}
    assert still_no_better({**layer, "tried": [now]})
    assert not still_no_better({**layer, "tried": [now, tried]})
    assert not still_no_better({**layer, "outcome": "switched", "tried": []})


SUNG_TEXT = [f"walking{i} through the garden{i} of morning{i}" for i in range(20)]
OTHER_TEXT = [f"electric{i} city under thunder{i} tonight" for i in range(20)]


def _sung(lines, score=0.8):
    words = [word for line in lines for word in line.split()]
    return _words(*((w, float(i)) for i, w in enumerate(words)), score=score)


def test_another_songs_lyrics_are_told_from_misheard_ones():
    other = "\n".join(OTHER_TEXT)
    assert is_another_song(other, "plain", _sung(SUNG_TEXT))
    # Badly out of sync, or half misheard, is still this song.
    assert not is_another_song("\n".join(SUNG_TEXT[::-1]), "plain", _sung(SUNG_TEXT))
    mixed = "\n".join(OTHER_TEXT[:15] + SUNG_TEXT[:5])
    assert not is_another_song(mixed, "plain", _sung(SUNG_TEXT))
    # An unsure or short transcript can't say.
    assert not is_another_song(other, "plain", _sung(SUNG_TEXT, score=0.5))
    assert not is_another_song(other, "plain", _sung(SUNG_TEXT[:5]))


def test_japanese_lyrics_on_a_song_sung_in_english_are_another_songs():
    lyrics = "彼が言った言葉\n何度も思い返して"
    assert is_another_song(lyrics, "plain", _sung(SUNG_TEXT, score=0.5))


def test_words_the_aligner_left_out_get_a_time():
    lrc = "[00:10.00]add up to nada.(Up\n[00:14.00]oh no\n[00:18.00]but they"
    words = _words(("add", 10.0), ("up", 10.5), ("to", 11.0), ("nada.(", 11.5))
    words += _words(("(Up", 12.0), ("but", 18.2), ("they", 18.6))
    words = [{**w, "line_index": 0} for w in words]
    filled = with_every_word({"words": words, "mean_score": 0.6}, lrc)
    assert recompute_alignment_line_indices(filled["words"], content=lrc) is not None
    starts = [w["start"] for w in filled["words"]]
    assert starts == sorted(starts)
    assert [w["line_index"] for w in filled["words"]] == [0, 0, 0, 0, 1, 1, 2, 2]
    assert 14.0 <= filled["words"][4]["start"] < 18.2
    assert filled["mean_score"] == 0.6
    # The last line left out, with nothing after it.
    cut = with_every_word({"words": words[:5], "mean_score": 0.6}, lrc)
    assert cut["words"][-1]["word"] == "they" and cut["words"][-2]["start"] == 18.0

"""Comparing lyrics with what was heard, and choosing between copies."""

from app.services.lyrics_heard import (
    Copy,
    better_copies,
    clearly_heard,
    heard_shift,
    on_time_share,
    timed_words,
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
    assert better_copies(now, [_copy(0.9, sung=0.5)]) == []
    assert better_copies(now, [_copy(0.9, score=0.4)]) == []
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

"""Filling in the lines a lyrics page leaves out, from a transcript and the audio."""

import numpy as np
import pytest

from app.services.lyrics_alignment import FRAMES_PER_SECOND, LetterScores
from app.services.lyrics_analysis import parse_lrc_lines
from app.services.lyrics_fill import fill_lyrics, page_lines, sound

LABELS = ["-", "|", *"abcdefghijklmnopqrstuvwxyz", "'"]
TAG = "Won't you tag along"
PAGE = f"""[Verse]
Making my way toward Cleveland
Gonna dig my feet in the sand
City lights have burned my memory

[Chorus]
{TAG}
My sweet Elizabeth
"""


def _song(*sung, length=60.0):
    """(start, really sung, transcript) for each line -> transcript words, letters, map."""
    scores = np.full((int(length * FRAMES_PER_SECOND), len(LABELS)), -12.0)
    scores[:, 0] = -0.01
    words, singing = [], []
    for start, real, heard in sung:
        spelled = "|".join(real.lower().split())
        for k, letter in enumerate(spelled):
            frame = int(start * FRAMES_PER_SECOND) + k * 4
            scores[frame] = -12.0
            scores[frame, LABELS.index(letter)] = -0.01
        end = start + len(spelled) * 4 / FRAMES_PER_SECOND
        if real:
            singing.append([start, end])
        else:
            end = start + 2
        step = (end - start) / max(len(heard.split()), 1)
        words += [
            {
                "word": word,
                "start": start + k * step,
                "end": start + (k + 1) * step,
                "score": 0.8,
            }
            for k, word in enumerate(heard.split())
        ]
    return words, LetterScores(scores, LABELS), {"lead": singing, "backing": None}


VERSE = [
    (2, "making my way toward cleveland", "making my way to cleveland"),
    (6, "gonna dig my feet in the sand", "gonna dig my feet in the sand"),
    (10, "city lights have burned my memory", "city lights have burned my memory"),
]
CHORUS = [
    (14, "won't you tag along", "Won't you tag along"),
    (18, "my sweet elizabeth", "my sweet Elizabeth"),
]


def _shown(filled):
    return [(round(line.start), line.text, line.kind) for line in filled.lines]


def test_alike_sounding_words():
    assert sound("take a loan") == sound("tag a loan")
    assert sound("tag along") != sound("sweet Elizabeth")


def test_page_lines_leave_out_headers_and_unknown_words():
    lines, starts = page_lines(
        "[Chorus]\nCut from [?] the fold\nYou might also like\nMe"
    )
    assert lines == ["Cut from the fold", "Me"]
    assert starts == [True, True]


def test_a_complete_page_gets_nothing_added():
    filled = fill_lyrics(PAGE, *_song(*VERSE, *CHORUS))
    assert filled
    assert [line.kind for line in filled.lines] == ["page"] * 5
    assert (filled.covered_share, filled.lost) == (1.0, [])


def test_misheard_repeats_come_back_as_the_real_line():
    filled = fill_lyrics(
        PAGE,
        *_song(
            *VERSE,
            *CHORUS,
            (24, "won't you tag along", "Won't you take a loan"),
            (28, "won't you tag along", "Won't you take a loan"),
        ),
    )
    assert filled
    assert _shown(filled)[-2:] == [(24, TAG, "repeat"), (28, TAG, "repeat")]


def test_singing_the_transcript_missed_is_found_from_the_audio():
    filled = fill_lyrics(PAGE, *_song(*VERSE, *CHORUS, (30, "my sweet elizabeth", "")))
    assert filled
    assert _shown(filled)[-1] == (30, "My sweet Elizabeth", "repeat")


def test_words_over_an_instrumental_are_left_out():
    filled = fill_lyrics(PAGE, *_song(*VERSE, *CHORUS, (40, "", "won't you tag along")))
    assert filled and len(filled.lines) == 5


def test_a_line_heard_as_something_else_goes_between_its_neighbours():
    misheard = (6, "xxxx zzz qqqq vvvv jjjj", "Pumpkin orchard umbrella")
    filled = fill_lyrics(PAGE, *_song(VERSE[0], misheard, VERSE[2], *CHORUS))
    assert filled
    assert _shown(filled)[1] == (6, "Gonna dig my feet in the sand", "page")
    assert filled.guesses == []


def test_singing_the_page_has_no_line_for_is_a_guess():
    filled = fill_lyrics(
        PAGE,
        *_song(
            *VERSE, *CHORUS, (30, "purple umbrella factory", "purple umbrella factory")
        ),
    )
    assert filled
    assert filled.guesses == ["Purple umbrella factory"]
    assert filled.covered_share < 1


def test_a_page_about_another_song_matches_nothing():
    other = "Tractor wheels are spinning in the rain\nNobody remembers how to steer"
    filled = fill_lyrics(other, *_song(*CHORUS))
    assert filled is None or filled.covered_share < 0.5


def test_lrc_lines_are_in_order():
    filled = fill_lyrics(PAGE, *_song(*VERSE, *CHORUS))
    assert filled
    lines = parse_lrc_lines(filled.lrc)
    times = [line["timestamp"] for line in lines]
    assert times == sorted(times)
    assert times[0] == pytest.approx(1.75)
    assert lines[3]["text"] == TAG

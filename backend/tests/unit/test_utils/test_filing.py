"""Tests for A–Z filing of artist and show names."""

import pytest

from app.utils.filing import filing_letter, filing_name


@pytest.mark.parametrize(
    "name, letter",
    [
        ("The Beatles", "B"),
        ("the killers", "K"),
        ("A Perfect Circle", "P"),
        ("An Horse", "H"),
        ("ABBA", "A"),
        ("Theory of a Deadman", "T"),
        ("Anastacia", "A"),
        ("Édith Piaf", "E"),
        ("Øystein", "#"),
        ("3 Doors Down", "#"),
        ("*NSYNC", "N"),
        ("The", "T"),
        ("", "#"),
        ('"Weird Al" Yankovic', "W"),
        ("“Weird Al” Yankovic", "W"),
        ("'Til Tuesday", "T"),
        ("...And You Will Know Us by the Trail of Dead", "A"),
        ("!!!", "#"),
        ("$uicideboy$", "S"),
        ("$NOT", "S"),
    ],
)
def test_filing_letter(name, letter):
    assert filing_letter(name) == letter


def test_filing_name_sorts_articles_and_accents_in_place():
    names = ["The Beatles", "Beck", "Björk", "Blondie", "A Ha", "Adele"]
    assert sorted(names, key=filing_name) == [
        "Adele",
        "The Beatles",
        "Beck",
        "Björk",
        "Blondie",
        "A Ha",
    ]


def test_filing_name_reads_dollar_sign_as_s():
    names = ["A$AP Rocky", "Aaliyah", "Audioslave"]
    assert sorted(names, key=filing_name) == ["Aaliyah", "A$AP Rocky", "Audioslave"]

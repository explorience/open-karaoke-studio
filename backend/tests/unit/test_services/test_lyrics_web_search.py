"""Finding a song's lyrics in web pages, by matching them to a transcript."""

from unittest.mock import MagicMock, Mock, patch

import pytest

from app.services import lyrics_web_search as web
from app.services.lyrics_options import SongSearch
from app.services.lyrics_retiming import lyrics_words_key

VERSE_1 = [
    "Paper lanterns over Miller Creek",
    "Seven wooden boats have sprung a leak",
    "Grandma keeps a compass in her shoe",
    "Every needle swings around to you",
]
CHORUS = [
    "So row me past the lighthouse, Caroline",
    "The harbour bells are ringing out of time",
]
VERSE_2 = [
    "Copper kettles whistle through the fog",
    "Someone taught the ferryman to clog",
    "Barnacles are dancing on the pier",
    "Half the town has waited up all year",
]
LYRICS = [*VERSE_1, *CHORUS, *VERSE_2, *CHORUS]
OTHER_SONG = [
    "Tractor wheels are spinning in the rain",
    "Nobody remembers how to steer the train",
    "My accountant bought a purple kangaroo",
    "Tuesday is the day we paint the kitchen blue",
    "Gravel in the gearbox, marbles in the sink",
    "Forty thousand penguins at the skating rink",
    "Who put all the pepper in the lemonade",
    "Underneath the bleachers with the last parade",
]
SONG = SongSearch(song_id="s1", title="Miller Creek", artist="The Example Band")
PUBLIC_ADDRESS = "93.184.216.34"


def _asr(text):
    return [
        {"word": w, "start": i * 0.4, "end": i * 0.4 + 0.3, "score": 0.9}
        for i, w in enumerate(text.split())
    ]


# What the transcript heard: a few words wrong, as they always are.
HEARD = _asr(
    " ".join(LYRICS)
    .replace("Miller Creek", "millet creep")
    .replace("to clog", "the clock")
)


def _page(body, site="band.example"):
    return web.Page(site, f"<html><body>{body}</body></html>".encode())


def _lines(found):
    return [line for line in found.text.splitlines() if line]


# --- finding the lyrics in a page


def test_lyrics_in_their_own_element():
    page = _page(
        "<nav><ul><li>music</li><li>merch</li></ul></nav><h2>Miller Creek</h2>"
        f"<div class='lyricsText'>{'<br>'.join(LYRICS)}</div>"
        "<div>all rights reserved</div>"
    )
    found = web.extract_lyrics(page, HEARD, SONG.title)
    assert found and found.fits
    assert _lines(found) == LYRICS


def test_menus_comments_and_scripts_are_left_out():
    verses = "".join(
        f"<p>{'<br/>'.join(verse)}</p>" for verse in (VERSE_1, CHORUS, VERSE_2, CHORUS)
    )
    page = _page(
        "<script>var a = 'Paper lanterns over';</script><!-- Copper kettles -->"
        f"<div><article>{verses}</article>"
        "<section><p>Great song, saw them play it in the rain last year</p>"
        "<p>Is the new record out on vinyl yet?</p></section></div>"
    )
    found = web.extract_lyrics(page, HEARD, SONG.title)
    assert found and found.fits
    assert _lines(found) == LYRICS


def test_one_song_out_of_an_album_page():
    page = _page(
        "<div>"
        f"<p><b>Purple Kangaroo</b></p><p>{'<br>'.join(OTHER_SONG)}</p>"
        f"<p><b>Miller Creek</b></p><p>{'<br>'.join([*VERSE_1, *CHORUS])}</p>"
        f"<p>{'<br>'.join([*VERSE_2, *CHORUS])}</p>"
        f"<p><b>Penguins</b></p><p>{'<br>'.join(reversed(OTHER_SONG))}</p>"
        "</div>"
    )
    found = web.extract_lyrics(page, HEARD, SONG.title)
    assert found and found.fits
    assert _lines(found) == LYRICS


def test_buttons_beside_the_lyrics_are_left_out():
    page = _page(
        "<div>Home</div><div>Store</div>"
        f"<div>{'<br>'.join(LYRICS)}</div><div>Share lyrics</div><div>About</div>"
    )
    found = web.extract_lyrics(page, HEARD, SONG.title)
    assert found and _lines(found) == LYRICS


def test_a_misheard_first_verse_is_kept():
    misheard = "Hay bird, land turns, oh fur mill, a Greek, heaven would in votes."
    heard = _asr(" ".join([misheard, *CHORUS, *VERSE_2, *CHORUS, *VERSE_2, *CHORUS]))
    lyrics = [*VERSE_1, "", *CHORUS, *VERSE_2, *CHORUS, *VERSE_2, *CHORUS]
    found = web.extract_lyrics(_page(f"<div>{'<br>'.join(lyrics)}</div>"), heard)
    assert found and _lines(found) == [line for line in lyrics if line]


def test_line_breaks_shown_with_css():
    text = "\n".join(LYRICS)
    page = _page(f"<div style='white-space: pre-line'>{text}</div>")
    found = web.extract_lyrics(page, HEARD, SONG.title)
    assert found and found.fits
    assert _lines(found) == LYRICS


@pytest.mark.parametrize("lines", [VERSE_1, OTHER_SONG], ids=["snippet", "other song"])
def test_pages_without_the_whole_song_do_not_fit(lines):
    found = web.extract_lyrics(_page(f"<div>{'<br>'.join(lines)}</div>"), HEARD)
    assert found is None or not found.fits


def test_a_very_deeply_nested_page():
    page = _page("<div>" * 3000 + "<br>".join(LYRICS) + "</div>" * 3000)
    found = web.extract_lyrics(page, HEARD)
    assert found and found.fits


def test_a_short_transcript_matches_nothing():
    page = _page(f"<div>{'<br>'.join(LYRICS)}</div>")
    assert web.extract_lyrics(page, _asr(" ".join(VERSE_1[:2]))) is None


def test_one_option_per_text_and_reported_words_are_skipped():
    text = "\n".join(LYRICS)
    good = _page(f"<div>{'<br>'.join(LYRICS)}</div>", "one.example")
    copy = _page(f"<pre>{text}</pre>", "two.example")
    with (
        patch.object(web, "search_pages", return_value=["a", "b"]),
        patch.object(web, "fetch_pages", return_value=[good, copy]),
    ):
        options = web.find_web_lyrics(SONG, HEARD)
        rejected = {str(lyrics_words_key(text, "plain"))}
        assert web.find_web_lyrics(SONG, HEARD, rejected) == []
    assert [(o.source, o.kind, o.provider) for o in options] == [
        ("web", "plain", "one.example")
    ]


# --- searching


def _search(status=200, urls=()):
    response = Mock(status_code=status)
    response.json.return_value = {"web": {"results": [{"url": u} for u in urls]}}
    with (
        patch.object(web, "brave_api_key", return_value="key"),
        patch.object(web, "sleep"),
        patch.object(web.requests, "get", return_value=response),
    ):
        return web.search_pages(SONG)


def test_no_key_no_search():
    with (
        patch.object(web, "brave_api_key", return_value=""),
        patch.object(web.requests, "get") as get,
    ):
        assert web.search_pages(SONG) == []
    get.assert_not_called()


def test_video_sites_are_skipped():
    urls = ["https://www.youtube.com/watch?v=1", "https://band.example/lyrics"]
    assert _search(urls=urls) == ["https://band.example/lyrics"]


def test_a_rate_limited_search_is_tried_once_more():
    ok = Mock(status_code=200)
    ok.json.return_value = {"web": {"results": [{"url": "https://band.example/"}]}}
    with (
        patch.object(web, "brave_api_key", return_value="key"),
        patch.object(web, "sleep"),
        patch.object(web.requests, "get", side_effect=[Mock(status_code=429), ok]),
    ):
        assert web.search_pages(SONG) == ["https://band.example/"]


@pytest.mark.parametrize("status", [401, 402, 429, 500])
def test_a_failed_search_finds_nothing(status):
    assert _search(status, ["https://band.example/lyrics"]) == []


# --- fetching


def _resolves_to(address):
    return patch.object(
        web.socket, "getaddrinfo", return_value=[(2, 1, 6, "", (address, 0))]
    )


def _response(**fields):
    response = MagicMock(
        is_redirect=False,
        status_code=200,
        headers={"Content-Type": "text/html"},
        encoding="utf-8",
    )
    response.configure_mock(**fields)
    response.__enter__.return_value = response
    response.__exit__.return_value = False
    return response


def _fetch(response):
    with (
        _resolves_to(PUBLIC_ADDRESS),
        patch.object(web.requests.Session, "get", return_value=response),
    ):
        return web.fetch_page("https://www.band.example/x")


@pytest.mark.parametrize(
    "address", ["127.0.0.1", "192.168.1.10", "172.30.250.10", "169.254.169.254", "::1"]
)
def test_private_addresses_are_never_fetched(address):
    with _resolves_to(address), patch.object(web.requests.Session, "get") as get:
        assert web.fetch_page("http://somewhere.example/") is None
    get.assert_not_called()


@pytest.mark.parametrize(
    "url", ["file:///etc/passwd", "ftp://a.example/", "http://a.example:6379/"]
)
def test_only_ordinary_web_addresses(url):
    with _resolves_to(PUBLIC_ADDRESS):
        assert not web._is_public_url(url)


def test_a_redirect_to_a_private_address_is_not_followed():
    def resolve(host, *_args, **_kwargs):
        address = PUBLIC_ADDRESS if host == "band.example" else "127.0.0.1"
        return [(2, 1, 6, "", (address, 0))]

    redirect = _response(is_redirect=True, headers={"Location": "http://inside/"})
    with (
        patch.object(web.socket, "getaddrinfo", side_effect=resolve),
        patch.object(web.requests.Session, "get", return_value=redirect) as get,
    ):
        assert web.fetch_page("https://band.example/") is None
    assert get.call_count == 1


def test_a_fetched_page_keeps_its_site_name():
    response = _response()
    response.iter_content.return_value = [b"<p>hi</p>"]
    page = _fetch(response)
    assert page == web.Page("band.example", b"<p>hi</p>")


@pytest.mark.parametrize(
    "fields",
    [{"headers": {"Content-Type": "application/pdf"}}, {"status_code": 403}],
    ids=["not html", "refused"],
)
def test_other_files_and_refusals_are_dropped(fields):
    assert _fetch(_response(**fields)) is None


def test_a_page_over_the_size_limit_is_dropped():
    response = _response()
    response.iter_content.return_value = [b"x" * (web.MAX_PAGE_BYTES + 1)]
    assert _fetch(response) is None

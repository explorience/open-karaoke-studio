"""Finding a song's lyrics in web pages, by matching them to a transcript."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from unittest.mock import Mock, patch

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


@pytest.mark.parametrize("chords", ["Am  Am/G  F#m7", "| C  F | G |", "Am 7x"])
def test_a_chord_sheet_without_its_chords_and_headings(chords):
    def sheet(lines):
        return "\n".join(f"{chords}\n{line}" for line in lines)

    body = "\n\n".join(
        [sheet(VERSE_1), "Chorus", sheet(CHORUS), "Verse 2:", sheet(VERSE_2 + CHORUS)]
    )
    found = web.extract_lyrics(_page(f"<pre>{body}</pre>"), HEARD)
    assert found and found.fits
    assert _lines(found) == LYRICS
    assert "\n\n".join(["\n".join(VERSE_1), "\n".join(CHORUS)]) in found.text


def test_chords_inside_the_lines_are_left_out():
    body = "<br>".join(f"[Am]{line}[C/G]" for line in LYRICS)
    found = web.extract_lyrics(_page(f"<div>{body}</div>"), HEARD)
    assert found and _lines(found) == LYRICS


def test_sung_letters_are_not_chords():
    lyrics = [*VERSE_1, "A B C", *CHORUS, "A B C", *VERSE_2, "A B C", *CHORUS]
    found = web.extract_lyrics(
        _page(f"<div>{'<br>'.join(lyrics)}</div>"), _asr(" ".join(lyrics))
    )
    assert found and _lines(found) == lyrics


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


@pytest.fixture
def site():
    """A web server on this machine; returns its address and what it was asked."""
    asked = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            status, headers, body = PAGES[self.path]
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.end_headers()
            try:
                for chunk in body:
                    self.wfile.write(chunk)
            except OSError:
                asked.append("hung up")

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", asked
    server.shutdown()
    server.server_close()


HTML = {"Content-Type": "text/html; charset=utf-8"}
PAGES = {
    "/page": (200, HTML, [b"<p>hi</p>"]),
    "/pdf": (200, {"Content-Type": "application/pdf"}, [b"hi"]),
    "/refused": (403, HTML, [b"no"]),
    "/huge": (200, HTML, [b"x" * 65536] * 64),
    "/moved": (302, {"Location": "/page"}, [b"x" * 65536] * 1000),
    "/loop": (302, {"Location": "/loop"}, []),
}


@pytest.fixture
def local_allowed():
    """Let fetch_page reach the test server, which is on a private address."""
    with (
        patch.object(web, "_is_public_url", return_value=True),
        patch.object(web, "_is_public_address", return_value=True),
    ):
        yield


@pytest.mark.parametrize(
    "address", ["127.0.0.1", "192.168.1.10", "172.30.250.10", "169.254.169.254", "::1"]
)
def test_private_addresses_are_never_fetched(address):
    with _resolves_to(address), patch.object(web.urllib3.PoolManager, "request") as get:
        assert web.fetch_page("http://somewhere.example/") is None
    get.assert_not_called()


@pytest.mark.parametrize(
    "url", ["file:///etc/passwd", "ftp://a.example/", "http://a.example:6379/"]
)
def test_only_ordinary_web_addresses(url):
    with _resolves_to(PUBLIC_ADDRESS):
        assert not web._is_public_url(url)


def test_a_name_that_turns_private_when_connecting_gets_nothing_sent(site):
    address, asked = site
    with patch.object(web, "_is_public_url", return_value=True):
        assert web.fetch_page(f"{address}/page") is None
    assert asked == []


def test_the_host_checked_is_the_host_connected_to():
    # Python's own parser reads this as public.example, the request as 127.0.0.1.
    with patch.object(web.socket, "getaddrinfo") as lookup:
        lookup.return_value = [(2, 1, 6, "", ("127.0.0.1", 0))]
        assert not web._is_public_url("http://127.0.0.1\\@public.example/")
    assert all(call.args[0] == "127.0.0.1" for call in lookup.call_args_list)


def test_a_redirect_is_checked_before_its_followed(site):
    address, asked = site
    with (
        patch.object(web, "_is_public_url", side_effect=[True, False]) as check,
        patch.object(web, "_is_public_address", return_value=True),
    ):
        assert web.fetch_page(f"{address}/moved") is None
    assert check.call_args.args == (f"{address}/page",)
    assert "/page" not in asked


def test_a_redirect_is_followed_without_reading_its_body(site, local_allowed):
    address, asked = site
    page = web.fetch_page(f"{address}/moved")
    assert page == web.Page("127.0.0.1", b"<p>hi</p>", "utf-8")
    assert asked[0] == "/moved"


def test_redirects_stop(site, local_allowed):
    address, asked = site
    assert web.fetch_page(f"{address}/loop") is None
    assert len(asked) == web.MAX_REDIRECTS + 1


@pytest.mark.parametrize("path", ["/pdf", "/refused", "/huge"])
def test_other_files_refusals_and_huge_pages_are_dropped(site, local_allowed, path):
    assert web.fetch_page(site[0] + path) is None


# --- pages that leave out repeats


def test_a_page_with_gaps_is_returned_only_for_filling():
    sung = _asr(" ".join([*VERSE_1, *CHORUS * 6]))
    page = _page(f"<div>{'<br>'.join([*VERSE_1, *CHORUS])}</div>")
    with (
        patch.object(web, "search_pages", return_value=["a"]),
        patch.object(web, "fetch_pages", return_value=[page]),
    ):
        assert web.find_web_lyrics(SONG, sung) == []
        [found] = web.find_web_lyrics(SONG, sung, to_fill=True)
    assert not web.covers_the_song(found.content, sung)

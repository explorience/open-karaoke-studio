"""
Looking for a song's lyrics on the open web, when no lyrics source has them.

One Brave search, then the pages it lists are fetched and searched for the
lyrics. An AI transcript of the recording is roughly what is sung, so the part
of a page that best matches it is the lyrics: no parser per site is needed,
and a page about another song has no part that matches.

Brave's terms don't allow storing its search results, so result lists and page
addresses are never saved or logged; a match keeps only its site's name.
"""

from __future__ import annotations

import ipaddress
import logging
import re
import socket
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, TimeoutError, as_completed
from dataclasses import dataclass, field
from statistics import median
from time import perf_counter, sleep
from typing import Any, Collection, Optional, Sequence
from urllib.parse import urljoin, urlsplit

import certifi
import requests
import urllib3
import urllib3.connection
import urllib3.util
from bs4 import BeautifulSoup
from bs4.element import NavigableString, PreformattedString, Tag

from app.services.lyrics_analysis import word_tokens
from app.services.lyrics_options import FoundOption, SongSearch, clean_plain
from app.services.lyrics_retiming import (
    lyrics_text_lines,
    lyrics_words_key,
    plan_retiming,
)
from app.services.lyrics_timing import log_lyrics_event

logger = logging.getLogger(__name__)

BRAVE_SEARCH_URL = "https://api.search.brave.com/res/v1/web/search"
# Brave's longest query.
MAX_QUERY_CHARS = 600
MAX_QUERY_WORDS = 75
# Brave's free plan answers one request a second.
RATE_LIMIT_WAIT_SECONDS = 1.2
USER_AGENT = "Mozilla/5.0 (compatible; lyrics-lookup/1.0)"

# Video, streaming and social sites: no lyrics in the page itself.
SKIPPED_SITES = (
    "youtube.com",
    "youtu.be",
    "spotify.com",
    "music.apple.com",
    "soundcloud.com",
    "deezer.com",
    "tidal.com",
    "tiktok.com",
    "instagram.com",
    "facebook.com",
)

MAX_PAGES = 8
MAX_PAGE_BYTES = 2_000_000
MAX_REDIRECTS = 3
REQUEST_TIMEOUT_SECONDS = 8.0
# How long fetching all the pages may take together.
FETCH_TIMEOUT_SECONDS = 12.0
MAX_WEB_OPTIONS = 3

# Share of the found text's words that are heard in the singing, in order.
# Below it, the text is another song or mostly page clutter.
MIN_HEARD_SHARE = 0.5
# Share of the sung words that are in the found text, in order. Below it, the
# page has a snippet, or writes a repeated chorus once.
MIN_COVERED_SHARE = 0.6
# A page that leaves out repeats is still worth filling in (lyrics_fill.py) from
# this share. The filled lyrics then have to reach MIN_COVERED_SHARE.
MIN_COVERED_SHARE_TO_FILL = 0.3
# A transcript this short matches almost anything.
MIN_TRANSCRIPT_WORDS = 30
MIN_LINES = 4
# A usual line with more words than this is prose, or lyrics whose line breaks were lost.
MAX_WORDS_PER_LINE = 15
# The sung lines grow to all of the page element they're in. When that adds more
# than this share of words, it may be another song in the same element.
MAX_ADDED_SHARE = 0.35

_SKIPPED_TAGS = {
    "script",
    "style",
    "noscript",
    "template",
    "head",
    "svg",
    "select",
    "button",
    "textarea",
    "iframe",
}
# Tags that start a new line; the first group also has a blank line around it.
_SPACED_TAGS = {"p", "pre", "blockquote", "h1", "h2", "h3", "h4", "h5", "h6"}
_BLOCK_TAGS = _SPACED_TAGS | {
    "article",
    "aside",
    "body",
    "dd",
    "div",
    "dl",
    "dt",
    "footer",
    "form",
    "header",
    "li",
    "main",
    "nav",
    "ol",
    "section",
    "table",
    "tbody",
    "td",
    "th",
    "tr",
    "ul",
}


# "Am", "F#m7", "Csus4", "C/G".
_CHORD = (
    r"[A-G][#b♯♭]?(?:maj|min|dim|aug|m|M)?\d{0,2}"
    r"(?:(?:sus|add|maj|[#b♯♭])\d{0,2})*(?:/[A-G][#b♯♭]?)?"
)
_CHORD_RE = re.compile(_CHORD)
_INLINE_CHORD_RE = re.compile(rf"\[{_CHORD}\]")  # "[Am]Men walking [C]home"
_BETWEEN_CHORDS_RE = re.compile(r"(?:[\s|()\-–—,]|\b(?:x\d+|\d+x)\b)+")  # or "x2"
MIN_CHORD_LINES = 3
MIN_CHORD_LINE_SHARE = 0.25
# A heading with no brackets around it. "[Chorus]" is lyrics_retiming's.
_BARE_HEADING_RE = re.compile(
    r"\(?(?:verse|(?:pre-?)?chorus|bridge|intro|outro|interlude|instrumental)"
    r"(?:\s*\d+)?\)?\s*:?",
    re.IGNORECASE,
)


@dataclass
class Page:
    site: str
    html: bytes
    encoding: Optional[str] = None


@dataclass
class ExtractedLyrics:
    text: str
    heard_share: float
    covered_share: float

    @property
    def fits(self) -> bool:
        return (
            self.heard_share >= MIN_HEARD_SHARE
            and self.covered_share >= MIN_COVERED_SHARE
        )

    @property
    def fits_once_filled(self) -> bool:
        return (
            self.heard_share >= MIN_HEARD_SHARE
            and self.covered_share >= MIN_COVERED_SHARE_TO_FILL
        )

    @property
    def match(self) -> float:
        return _balance(self.heard_share, self.covered_share)


def _balance(a: float, b: float) -> float:
    """Harmonic mean: high only when both are."""
    return 2 * a * b / (a + b) if a + b else 0.0


# --- searching --------------------------------------------------------------


def brave_api_key() -> str:
    from app.config import get_config

    return get_config().BRAVE_SEARCH_API_KEY


def can_search_web(title: Optional[str], artist: Optional[str]) -> bool:
    return bool((title or "").strip() and (artist or "").strip() and brave_api_key())


def _is_skipped(host: str) -> bool:
    return any(host == site or host.endswith(f".{site}") for site in SKIPPED_SITES)


def _ask_brave(key: str, query: str) -> requests.Response:
    return requests.get(
        BRAVE_SEARCH_URL,
        params={
            "q": query,
            "count": "20",
            "result_filter": "web",
            "safesearch": "off",
        },
        headers={"X-Subscription-Token": key, "Accept": "application/json"},
        timeout=REQUEST_TIMEOUT_SECONDS,
    )


def search_pages(song: SongSearch) -> list[str]:
    """Addresses of pages that may have the song's lyrics; none on any failure."""
    key = brave_api_key()
    if not key or not song.title or not song.artist:
        return []
    words = f"{song.artist} {song.title} lyrics".split()[-MAX_QUERY_WORDS:]
    try:
        response = _ask_brave(key, " ".join(words)[:MAX_QUERY_CHARS])
        if response.status_code == 429:
            sleep(RATE_LIMIT_WAIT_SECONDS)
            response = _ask_brave(key, " ".join(words)[:MAX_QUERY_CHARS])
        if response.status_code != 200:
            reason = {
                401: "the API key was refused",
                402: "out of credit, or over the monthly limit",
                403: "the API key was refused",
                429: "too many requests",
            }.get(response.status_code, "unexpected answer")
            logger.warning(
                "Brave lyrics search failed for song %s: HTTP %s, %s",
                song.song_id,
                response.status_code,
                reason,
            )
            return []
        results = (response.json().get("web") or {}).get("results") or []
    except (requests.RequestException, ValueError, AttributeError) as exc:
        logger.warning(
            "Brave lyrics search failed for song %s: %s",
            song.song_id,
            type(exc).__name__,
        )
        return []

    urls: list[str] = []
    for result in results:
        url = result.get("url") if isinstance(result, dict) else None
        if not isinstance(url, str) or url in urls:
            continue
        try:
            host = (urlsplit(url).hostname or "").lower()
        except ValueError:
            continue
        if host and not _is_skipped(host):
            urls.append(url)
    return urls[:MAX_PAGES]


# --- fetching ---------------------------------------------------------------


def _is_public_address(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return ip.is_global and not ip.is_multicast


class _PrivateAddressError(urllib3.exceptions.HTTPError):
    """A web page's host led to this machine or its networks."""


def _check_peer(sock: socket.socket) -> socket.socket:
    """Refuse a connection to a private address before anything is sent on it.

    The name is looked up again when connecting, so checking it beforehand
    isn't enough: it can answer differently the second time.
    """
    try:
        public = _is_public_address(sock.getpeername()[0])
    except OSError:
        public = False
    if not public:
        sock.close()
        raise _PrivateAddressError("not a public address")
    return sock


class _PublicHTTPConnection(urllib3.connection.HTTPConnection):
    def _new_conn(self) -> socket.socket:
        return _check_peer(super()._new_conn())


class _PublicHTTPSConnection(urllib3.connection.HTTPSConnection):
    def _new_conn(self) -> socket.socket:
        return _check_peer(super()._new_conn())


class _PublicHTTPPool(urllib3.HTTPConnectionPool):
    ConnectionCls = _PublicHTTPConnection  # type: ignore[assignment]


class _PublicHTTPSPool(urllib3.HTTPSConnectionPool):
    ConnectionCls = _PublicHTTPSConnection  # type: ignore[assignment]


def _public_http() -> urllib3.PoolManager:
    """urllib3 itself, not requests: requests reads a redirect's whole body,
    and uses proxies and .netrc logins from the environment."""
    http = urllib3.PoolManager(
        cert_reqs="CERT_REQUIRED",
        ca_certs=certifi.where(),
        headers={"User-Agent": USER_AGENT},
        timeout=REQUEST_TIMEOUT_SECONDS,
        retries=False,
    )
    http.pool_classes_by_scheme = {"http": _PublicHTTPPool, "https": _PublicHTTPSPool}
    return http


def _is_public_url(url: str) -> bool:
    """An ordinary web address outside this machine and its networks."""
    try:
        # The parser the request uses, so both see the same host.
        parts = urllib3.util.parse_url(url)
    except urllib3.exceptions.HTTPError:
        return False
    if parts.scheme not in ("http", "https") or not parts.host:
        return False
    if parts.port not in (None, 80, 443):
        return False
    try:
        found = socket.getaddrinfo(
            parts.host.strip("[]"), None, type=socket.SOCK_STREAM
        )
    except (OSError, ValueError):
        return False
    return bool(found) and all(_is_public_address(str(e[4][0])) for e in found)


def fetch_page(url: str) -> Optional[Page]:
    """The page's HTML, or None when it's refused, too big, too slow or not HTML."""
    deadline = perf_counter() + FETCH_TIMEOUT_SECONDS
    with _public_http() as http:
        for _ in range(MAX_REDIRECTS + 1):
            if perf_counter() > deadline or not _is_public_url(url):
                return None
            try:
                response = http.request(
                    "GET", url, redirect=False, preload_content=False
                )
            except (urllib3.exceptions.HTTPError, OSError, ValueError):
                return None
            try:
                target = response.get_redirect_location()
                if target:
                    url = urljoin(url, target)
                    continue
                content_type = response.headers.get("Content-Type", "").lower()
                if response.status != 200 or "html" not in content_type:
                    return None
                body = bytearray()
                for chunk in response.stream(65536, decode_content=True):
                    body.extend(chunk)
                    if len(body) > MAX_PAGE_BYTES or perf_counter() > deadline:
                        return None
                charset = re.search(r"charset=[\"']?([\w-]+)", content_type)
                host = urllib3.util.parse_url(url).host or ""
                return Page(
                    site=host.removeprefix("www."),
                    html=bytes(body),
                    encoding=charset.group(1) if charset else None,
                )
            except (urllib3.exceptions.HTTPError, OSError, ValueError):
                return None
            finally:
                # Closed, not drained: the rest of the body is never read.
                response.close()
    return None


def fetch_pages(urls: Sequence[str]) -> list[Page]:
    """The pages that could be fetched in time, in search order."""
    if not urls:
        return []
    pages: dict[int, Page] = {}
    pool = ThreadPoolExecutor(max_workers=len(urls))
    futures = {pool.submit(fetch_page, url): i for i, url in enumerate(urls)}
    try:
        for future in as_completed(futures, timeout=FETCH_TIMEOUT_SECONDS):
            try:
                page = future.result()
            except Exception as exc:
                logger.warning("Fetching a lyrics page failed: %s", type(exc).__name__)
                continue
            if page is not None:
                pages[futures[future]] = page
    except TimeoutError:
        logger.info("Some lyrics pages were too slow and were left out")
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return [pages[i] for i in sorted(pages)]


# --- finding the lyrics in a page -------------------------------------------


@dataclass
class _Line:
    text: str = ""
    # The block element the text is directly in, or the style it shares with
    # others when lyrics are split over several (see _page_lines).
    element: Any = 0
    tokens: list[str] = field(default_factory=list)


def _chords(text: str) -> list[str]:
    """The line's chords, when it has nothing else on it."""
    parts = [part for part in _BETWEEN_CHORDS_RE.split(text) if part]
    return parts if all(_CHORD_RE.fullmatch(part) for part in parts) else []


def _without_chords(lines: Sequence[_Line]) -> list[_Line]:
    """The lines without a chord sheet's chords.

    "A B C" can be sung, so lines of chords go only when at least three have a
    chord that can't be a letter ("Am", "G7"), or when they're a good share of
    the lines they're among.
    """
    chords = {id(line): found for line in lines if (found := _chords(line.text))}
    clear = sum(any(len(c) > 1 for c in found) for found in chords.values())
    sizes = Counter(line.element for line in lines if line.text)
    among = Counter(line.element for line in lines if id(line) in chords)

    def is_sheet(element: Any) -> bool:
        return clear >= MIN_CHORD_LINES or among[element] >= max(
            MIN_CHORD_LINES, MIN_CHORD_LINE_SHARE * sizes[element]
        )

    return [
        line for line in lines if id(line) not in chords or not is_sheet(line.element)
    ]


def _page_lines(soup: BeautifulSoup, keep_newlines: bool) -> list[_Line]:
    """The page's text as lines.

    Line breaks in the HTML source count only inside <pre>, or everywhere with
    `keep_newlines` (pages that show them with CSS).
    """
    lines = [_Line()]
    styles: dict[Any, tuple[str, str]] = {}

    def break_line(tag: str) -> None:
        if lines[-1].text.strip():
            lines.append(_Line())
        if tag in _SPACED_TAGS and len(lines) > 1 and lines[-2].text.strip():
            lines.append(_Line())

    # Walked without recursion: real pages can be nested deeper than Python's
    # limit. A block element is pushed twice; the second visit closes it.
    stack: list[tuple[Any, int, bool, bool]] = [(soup, 0, keep_newlines, False)]
    while stack:
        node, element, newlines, closing = stack.pop()
        if closing:
            break_line(node.name)
            continue
        if isinstance(node, NavigableString):
            # Comments, doctypes and the like.
            if isinstance(node, PreformattedString):
                continue
            pieces = re.split(r"\r\n|\r|\n", str(node)) if newlines else [str(node)]
            for index, piece in enumerate(pieces):
                if index:
                    lines.append(_Line())
                if not lines[-1].text.strip():
                    lines[-1].element = element
                lines[-1].text += re.sub(r"[\s\u200b\ufeff]+", " ", piece)
            continue
        if not isinstance(node, Tag) or node.name in _SKIPPED_TAGS:
            continue
        if node.name == "br":
            lines.append(_Line(element=element))
            continue
        if node.name in _BLOCK_TAGS:
            break_line(node.name)
            element = id(node)
            if node.get("class"):
                styles[element] = (node.name, str(node["class"]))
            stack.append((node, element, newlines, True))
        inside = newlines or node.name == "pre"
        stack.extend(
            (child, element, inside, False) for child in reversed(node.contents)
        )
    for line in lines:
        line.text = _INLINE_CHORD_RE.sub("", line.text).strip()
        if _BARE_HEADING_RE.fullmatch(line.text):
            line.text = ""
    lines = _without_chords(lines)
    for line in lines:
        line.tokens = word_tokens(line.text)

    # Some sites split a song over several elements of one style, with ads
    # between them. Those count as one; single lines (buttons, credits) don't.
    sizes = Counter(line.element for line in lines if line.tokens)
    for line in lines:
        if sizes[line.element] >= MIN_LINES and line.element in styles:
            line.element = styles[line.element]
    return lines


def _sung_run(
    lines: Sequence[_Line], asr_tokens: Sequence[str]
) -> Optional[tuple[int, int]]:
    """The run of lines that reads most like the transcript.

    A word counts for a line when it and a neighbour are also sung side by
    side, and against it otherwise.
    """
    sung_pairs = set(zip(asr_tokens, asr_tokens[1:]))
    best_score = score = start = 0
    best: Optional[tuple[int, int]] = None
    for index, line in enumerate(lines):
        heard: set[int] = set()
        for position, pair in enumerate(zip(line.tokens, line.tokens[1:])):
            if pair in sung_pairs:
                heard.update((position, position + 1))
        if score <= 0:
            score, start = 0, index
        score += 2 * len(heard) - len(line.tokens)
        if score > best_score:
            best_score, best = score, (start, index + 1)
    return best


def _whole_lyrics(
    lines: Sequence[_Line], run: tuple[int, int]
) -> list[tuple[int, int]]:
    """The run without headings at its ends, plus lines the transcript misheard.

    Lyrics share an element, or a few; headings, buttons and credits are in
    elements of their own. So the run grows only inside the elements it starts
    and ends in, to all of them. When that adds a lot it may be another song,
    so the run grown only to whole verses is returned as well.
    """
    first, last = run
    sizes = Counter(line.element for line in lines[first:last] if line.tokens)
    if sum(n for n in sizes.values() if n >= 3) > sizes.total() / 2:

        def stray(line: _Line) -> bool:
            return not line.tokens or sizes[line.element] == 1

        while last - first > 1 and stray(lines[first]):
            first += 1
        while last - first > 1 and stray(lines[last - 1]):
            last -= 1

    def grow(over_blanks: bool) -> tuple[int, int]:
        start, end = first, last
        top, bottom = lines[first].element, lines[last - 1].element
        index = first - 1
        while index >= 0 and (
            lines[index].element == top if lines[index].tokens else over_blanks
        ):
            start = index if lines[index].tokens else start
            index -= 1
        index = last
        while index < len(lines) and (
            lines[index].element == bottom if lines[index].tokens else over_blanks
        ):
            end = index + 1 if lines[index].tokens else end
            index += 1
        return start, end

    def count(span: tuple[int, int]) -> int:
        return sum(len(line.tokens) for line in lines[span[0] : span[1]])

    whole = grow(over_blanks=True)
    if count(whole) <= count((first, last)) * (1 + MAX_ADDED_SHARE):
        return [whole]
    return [whole, grow(over_blanks=False)]


def _clean(lines: Sequence[str], title: str) -> str:
    """The found lines as lyrics: no title line on top, single blank lines."""
    text = re.sub(r"\n{3,}", "\n\n", clean_plain("\n".join(lines)))
    first, _, rest = text.partition("\n")
    heading = " ".join(word_tokens(first))
    name = " ".join(word_tokens(title))
    headings = {"lyrics", f"{name} lyrics", f"lyrics {name}"}
    # A song can open with its own title, so a bare title goes only when a
    # blank line sets it apart.
    if heading in headings or (heading and heading == name and rest.startswith("\n")):
        text = rest.strip()
    return text


def _measure(text: str, asr_words: Sequence[dict[str, Any]]) -> ExtractedLyrics:
    lines = lyrics_text_lines(text, "plain")
    plan = plan_retiming(lines, asr_words)
    heard = plan["match_ratio"] if plan else 0.0
    text_count = sum(len(word_tokens(line)) for line in lines)
    sung_count = sum(len(word_tokens(str(w.get("word", "")))) for w in asr_words)
    covered = heard * text_count / sung_count if sung_count else 0.0
    return ExtractedLyrics(text, round(heard, 3), round(covered, 3))


def covers_the_song(text: str, asr_words: Sequence[dict[str, Any]]) -> bool:
    """The text can be the song's lyrics as it is, without filling in repeats."""
    return _measure(text, asr_words).fits


def extract_lyrics(
    page: Page, asr_words: Sequence[dict[str, Any]], title: str = ""
) -> Optional[ExtractedLyrics]:
    """The part of the page that best matches the transcript.

    None when nothing on it reads like lyrics. The caller checks `fits`.
    """
    asr_tokens = [t for w in asr_words for t in word_tokens(str(w.get("word", "")))]
    if len(asr_tokens) < MIN_TRANSCRIPT_WORDS:
        return None
    most_words = len(asr_tokens) / MIN_HEARD_SHARE
    soup = BeautifulSoup(page.html, "html.parser", from_encoding=page.encoding)
    best: Optional[ExtractedLyrics] = None
    for keep_newlines in (False, True):
        lines = _page_lines(soup, keep_newlines)
        run = _sung_run(lines, asr_tokens)
        if run is None:
            continue
        for first, last in _whole_lyrics(lines, run):
            part = [line for line in lines[first:last] if line.tokens]
            # A whole page of text can't fit, and would be slow to compare.
            if sum(len(line.tokens) for line in part) > most_words:
                continue
            if (
                len(part) < MIN_LINES
                or median(len(line.tokens) for line in part) > MAX_WORDS_PER_LINE
            ):
                continue
            text = _clean([line.text for line in lines[first:last]], title)
            found = _measure(text, asr_words)
            if best is None or (found.fits, found.match) > (best.fits, best.match):
                best = found
        if best is not None and best.fits:
            break
    return best


def find_web_lyrics(
    song: SongSearch,
    asr_words: Sequence[dict[str, Any]],
    rejected_keys: Collection[str] = (),
    *,
    to_fill: bool = False,
) -> list[FoundOption]:
    """Lyrics found on the web that match the transcript, best first.

    With `to_fill`, pages that leave out repeated parts are returned too: the
    caller fills them in, and leaves out the ones that then still don't cover
    the song (covers_the_song).

    Network only: call it with no database transaction open. Texts with the
    same words are returned once; ones reported as wrong are left out.
    """
    started = perf_counter()
    urls = search_pages(song)
    pages = fetch_pages(urls)
    matches: dict[str, tuple[ExtractedLyrics, Page]] = {}
    best: Optional[ExtractedLyrics] = None
    for page in pages:
        try:
            found = extract_lyrics(page, asr_words, song.title)
        except Exception as exc:
            # One strange page shouldn't cost the song the others.
            logger.warning(
                "Couldn't read a lyrics page for song %s: %s",
                song.song_id,
                type(exc).__name__,
            )
            continue
        if found is None:
            continue
        if best is None or found.match > best.match:
            best = found
        key = lyrics_words_key(found.text, "plain")
        fits = found.fits or (to_fill and found.fits_once_filled)
        if not fits or key is None or key in rejected_keys:
            continue
        if key not in matches or found.match > matches[key][0].match:
            matches[key] = (found, page)

    ranked = sorted(matches.values(), key=lambda m: m[0].match, reverse=True)
    ranked = ranked[:MAX_WEB_OPTIONS]
    log_lyrics_event(
        song.song_id,
        "lyrics_web_search_finished",
        pages_found=len(urls),
        pages_fetched=len(pages),
        matches=len(matches),
        best_heard_share=best.heard_share if best else None,
        best_covered_share=best.covered_share if best else None,
        site=ranked[0][1].site if ranked else None,
        elapsed_ms=round((perf_counter() - started) * 1000, 1),
    )
    return [
        FoundOption("web", "plain", found.text, provider=page.site)
        for found, page in ranked
    ]

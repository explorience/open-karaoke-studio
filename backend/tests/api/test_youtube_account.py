"""Tests for the linked YouTube account: the admin endpoints, and downloads
that use it only once YouTube asks to confirm the viewer's age."""

from pathlib import Path
from unittest.mock import patch

import pytest
from yt_dlp.utils import DownloadError

from app.db.models import YouTubeAccount
from app.exceptions import ServiceError
from app.services import youtube_account
from app.services.youtube_service import YouTubeService

URL = "/api/admin/youtube-account"
AGE_CHECK = DownloadError("ERROR: [youtube] abc: Sign in to confirm your age.")


def _line(name, domain=".youtube.com", prefix=""):
    return "\t".join([prefix + domain, "TRUE", "/", "TRUE", "1999999999", name, "v"])


SIGNED_IN = "\n".join(
    [
        "# Netscape HTTP Cookie File",
        _line("LOGIN_INFO", prefix="#HttpOnly_"),
        _line("SAPISID"),
        _line("SECRET", domain=".mybank.com"),
        _line("OTHER", domain=".notyoutube.com"),
    ]
)


class FakeYouTube:
    """Stands in for yt_dlp.YoutubeDL; each run takes the next answer."""

    def __init__(self, *answers, signs_out=False):
        self.answers = list(answers)
        self.signs_out = signs_out
        self.runs = []

    def __call__(self, opts):
        self.opts = opts
        self.runs.append(opts)
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        if self.signs_out and "cookiefile" in self.opts:
            Path(self.opts["cookiefile"]).write_text(_line("SAPISID"))
        return False

    def extract_info(self, url, download):
        if "cookiefile" in self.opts:
            assert "LOGIN_INFO" in Path(self.opts["cookiefile"]).read_text()
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture
def youtube():
    def use(*answers, **kwargs):
        fake = FakeYouTube(*answers, **kwargs)
        patcher = patch("yt_dlp.YoutubeDL", fake)
        patcher.start()
        patchers.append(patcher)
        return fake

    patchers = []
    yield use
    for patcher in patchers:
        patcher.stop()


class TestEndpoints:
    def test_nothing_linked(self, client):
        assert client.get(URL).json() == {"account": None}
        assert client.post(f"{URL}/check").status_code == 404

    def test_linking_checks_the_account_and_keeps_only_youtube_cookies(
        self, client, db, youtube
    ):
        youtube({"age_limit": 18})

        resp = client.put(URL, json={"cookies": SIGNED_IN})

        assert resp.status_code == 200
        assert resp.json()["account"]["status"] == "working"
        assert resp.json()["account"]["checkedAt"]
        assert "LOGIN_INFO" not in resp.text
        saved = db.query(YouTubeAccount).one().cookies
        assert "LOGIN_INFO" in saved and "SAPISID" in saved
        assert "SECRET" not in saved and "OTHER" not in saved

    @pytest.mark.parametrize(
        "cookies, message",
        [
            ("not a cookie file", "no YouTube cookies"),
            (_line("SECRET", domain=".mybank.com"), "no YouTube cookies"),
            (_line("VISITOR_INFO1_LIVE"), "aren't signed in"),
        ],
    )
    def test_refuses_a_file_that_is_not_signed_in(self, client, db, cookies, message):
        resp = client.put(URL, json={"cookies": cookies})

        assert resp.status_code == 400
        assert message in resp.json()["detail"]
        assert db.query(YouTubeAccount).count() == 0

    @pytest.mark.parametrize(
        "signs_out, status", [(True, "signed_out"), (False, "age_unverified")]
    )
    def test_says_why_youtube_refused(self, client, youtube, signs_out, status):
        youtube(AGE_CHECK, signs_out=signs_out)
        resp = client.put(URL, json={"cookies": SIGNED_IN})
        assert resp.json()["account"]["status"] == status

    def test_stays_linked_when_youtube_cannot_be_asked(self, client, youtube):
        youtube(*[DownloadError("timed out")] * 4)

        resp = client.put(URL, json={"cookies": SIGNED_IN})
        assert resp.json()["account"]["status"] == "unchecked"

        assert client.post(f"{URL}/check").status_code == 502

    def test_a_check_video_that_is_gone_moves_on_to_the_next(self, client, youtube):
        youtube(DownloadError("Video unavailable"), {"age_limit": 18})
        resp = client.put(URL, json={"cookies": SIGNED_IN})
        assert resp.json()["account"]["status"] == "working"

    def test_unlinking_deletes_the_cookies(self, client, db):
        youtube_account.link_account(SIGNED_IN)
        assert client.delete(URL).json() == {"account": None}
        assert db.query(YouTubeAccount).count() == 0

    def test_needs_an_admin(self, unauthenticated_client):
        assert unauthenticated_client.get(URL).status_code in (401, 403)
        resp = unauthenticated_client.put(URL, json={"cookies": SIGNED_IN})
        assert resp.status_code in (401, 403)


class TestDownloads:
    def test_an_ordinary_video_never_uses_the_account(self, youtube):
        youtube_account.link_account(SIGNED_IN)
        fake = youtube({"id": "abc"})

        YouTubeService().extract_video_info("abc")

        assert len(fake.runs) == 1
        assert "cookiefile" not in fake.runs[0]
        assert fake.runs[0]["js_runtimes"] == {}

    def test_other_errors_never_use_the_account(self, youtube):
        youtube_account.link_account(SIGNED_IN)
        fake = youtube(DownloadError("Sign in to confirm you're not a bot"))

        with pytest.raises(ServiceError):
            YouTubeService().extract_video_info("abc")
        assert len(fake.runs) == 1

    def test_an_age_check_is_tried_again_as_the_account(self, youtube, tmp_path):
        youtube_account.link_account(SIGNED_IN)
        fake = youtube(AGE_CHECK, {"id": "abc", "duration": 200, "vcodec": "none"})
        (tmp_path / "original.mp3").write_text("audio")

        YouTubeService().download_video("abc", song_id="s1", into=tmp_path)

        # Once without it, once with it: the combined video file isn't tried.
        assert ["cookiefile" in run for run in fake.runs] == [False, True]
        assert fake.runs[1]["js_runtimes"] == {"deno": {}}
        assert not Path(fake.runs[1]["cookiefile"]).exists()

    def test_without_an_account_it_is_tried_again_with_javascript(self, youtube):
        fake = youtube(AGE_CHECK, {"id": "abc"})

        assert YouTubeService().extract_video_info("abc") == {"id": "abc"}
        assert fake.runs[1]["js_runtimes"] == {"deno": {}}
        assert "cookiefile" not in fake.runs[1]

    def test_a_refused_account_is_reported(self, youtube):
        youtube_account.link_account(SIGNED_IN)
        youtube(AGE_CHECK, AGE_CHECK, signs_out=True)

        with pytest.raises(ServiceError, match="confirm your age"):
            YouTubeService().extract_video_info("abc")
        assert youtube_account.get_account()["status"] == "signed_out"

"""
The linked YouTube account, for age-restricted videos.

An admin links an account by uploading cookies exported from a browser that is
signed in to it. Downloads use it only after YouTube asks them to confirm
their age (see YouTubeService), since YouTube can ban an account that
downloads a lot.
"""

import logging
import re
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator, Optional

import yt_dlp
from yt_dlp.utils import DownloadError

from app.db.database import get_db_session
from app.db.models import YouTubeAccount
from app.exceptions import ServiceError, ValidationError
from app.utils.clock import utc_now

logger = logging.getLogger(__name__)

UNCHECKED = "unchecked"
WORKING = "working"
# YouTube ended the sign-in the cookies came from.
SIGNED_OUT = "signed_out"
# Signed in, but YouTube still won't show the account age-restricted videos.
AGE_UNVERIFIED = "age_unverified"

_ACCOUNT_ID = 1

# yt-dlp's signed-in YouTube players all need a JavaScript runtime.
ACCOUNT_JS_RUNTIMES: dict[str, dict[str, Any]] = {"deno": {}}

# Age-restricted videos that don't allow embedding, so only a signed-in adult
# can open them. Tried in order, in case YouTube removes one.
_CHECK_VIDEOS = ("xWIhjDgZ2hg", "Tq92D6wQ1mg")

_AGE_CHECK_PATTERN = re.compile(
    r"confirm your age|age.restricted|inappropriate for some users", re.IGNORECASE
)
# The cookies yt-dlp needs to count as signed in: LOGIN_INFO and one of these.
_SIGN_IN_COOKIES = {"SAPISID", "__Secure-1PAPISID", "__Secure-3PAPISID"}


def is_age_check(error: BaseException) -> bool:
    """Whether a yt-dlp error is YouTube asking the viewer to prove their age."""
    return bool(_AGE_CHECK_PATTERN.search(str(error)))


def _youtube_cookies(text: str) -> dict[str, str]:
    """The youtube.com cookies in a Netscape cookie file: name to whole line."""
    cookies = {}
    for line in text.splitlines():
        fields = line.removeprefix("#HttpOnly_").split("\t")
        if len(fields) != 7 or fields[0].startswith("#"):
            continue
        domain = fields[0].lstrip(".").lower()
        if domain == "youtube.com" or domain.endswith(".youtube.com"):
            cookies[fields[5]] = line
    return cookies


def _is_signed_in(cookies: dict[str, str]) -> bool:
    return "LOGIN_INFO" in cookies and not _SIGN_IN_COOKIES.isdisjoint(cookies)


def get_account() -> Optional[dict[str, Any]]:
    """The linked account's status, without its cookies. None if not linked."""
    with get_db_session() as db:
        account = db.get(YouTubeAccount, _ACCOUNT_ID)
        if account is None:
            return None
        return {
            "status": account.status,
            "linkedAt": f"{account.linked_at.isoformat()}Z",
            "checkedAt": (
                f"{account.checked_at.isoformat()}Z" if account.checked_at else None
            ),
        }


def link_account(cookie_file_text: str) -> None:
    """Link the account an exported cookie file is signed in to, replacing any
    other. Cookies for other sites are dropped."""
    cookies = _youtube_cookies(cookie_file_text)
    if not cookies:
        raise ValidationError(
            "That file has no YouTube cookies in it. Export cookies.txt from a "
            "youtube.com tab."
        )
    if not _is_signed_in(cookies):
        raise ValidationError(
            "Those cookies aren't signed in to YouTube. Sign in first, then "
            "export them again."
        )
    with get_db_session() as db:
        db.merge(
            YouTubeAccount(
                id=_ACCOUNT_ID,
                cookies="\n".join(
                    ["# Netscape HTTP Cookie File", *cookies.values(), ""]
                ),
                linked_at=utc_now(),
                status=UNCHECKED,
                checked_at=None,
            )
        )
        db.commit()


def unlink_account() -> None:
    with get_db_session() as db:
        db.query(YouTubeAccount).delete()
        db.commit()


@dataclass
class AccountSignIn:
    """The linked account's cookies in a temp file, for one yt-dlp run."""

    cookie_file: Path
    linked_at: datetime

    def still_signed_in(self) -> bool:
        """Read after the run: yt-dlp saves the cookies back when it finishes,
        and YouTube clears the sign-in ones when it has ended the sign-in."""
        return _is_signed_in(_youtube_cookies(self.cookie_file.read_text()))

    def record(self, status: str) -> None:
        """Save what YouTube made of the account, unless another was linked
        while this one was in use."""
        with get_db_session() as db:
            db.query(YouTubeAccount).filter(
                YouTubeAccount.linked_at == self.linked_at
            ).update({"status": status, "checked_at": utc_now()})
            db.commit()

    def record_refused(self) -> None:
        """Save why YouTube still asked this account for its age."""
        status = AGE_UNVERIFIED if self.still_signed_in() else SIGNED_OUT
        logger.warning("The linked YouTube account didn't pass: %s", status)
        self.record(status)


@contextmanager
def account_sign_in() -> Iterator[Optional[AccountSignIn]]:
    """The linked account, ready for yt-dlp's `cookiefile`. None if not linked.

    Each run gets its own copy, since yt-dlp writes to the file and the API
    and the workers can use the account at once.
    """
    with get_db_session() as db:
        account = db.get(YouTubeAccount, _ACCOUNT_ID)
        saved = (account.cookies, account.linked_at) if account else None
    if saved is None:
        yield None
        return

    cookies, linked_at = saved
    with tempfile.TemporaryDirectory(prefix="yt-account-") as folder:
        cookie_file = Path(folder) / "cookies.txt"
        cookie_file.write_text(cookies)
        yield AccountSignIn(cookie_file, linked_at)


def check_account() -> None:
    """Open an age-restricted video as the linked account and save whether
    YouTube allowed it. Raises ServiceError when that couldn't be settled."""
    for video_id in _CHECK_VIDEOS:
        with account_sign_in() as account:
            if account is None:
                raise ValidationError("No YouTube account is linked.")
            opts = {
                "quiet": True,
                "no_warnings": True,
                "noplaylist": True,
                "format": "bestaudio/best",
                "js_runtimes": ACCOUNT_JS_RUNTIMES,
                "cookiefile": str(account.cookie_file),
            }
            try:
                with yt_dlp.YoutubeDL(opts) as ydl:  # type: ignore[arg-type]
                    info = ydl.extract_info(
                        f"https://www.youtube.com/watch?v={video_id}", download=False
                    )
            except DownloadError as e:
                if is_age_check(e):
                    account.record_refused()
                    return
                logger.warning("YouTube account check on %s failed: %s", video_id, e)
                continue
            if info and info.get("age_limit") == 18:
                account.record(WORKING)
                return
            logger.warning("Check video %s is no longer age-restricted", video_id)
    raise ServiceError("Couldn't check the account with YouTube. Try again later.")

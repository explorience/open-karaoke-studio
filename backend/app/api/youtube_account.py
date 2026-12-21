"""
Admin endpoints for the linked YouTube account (age-restricted downloads).
"""

import logging
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.dependencies import get_db, require_admin
from app.db.models import User
from app.exceptions import ServiceError, ValidationError
from app.schemas.base import ApiModel
from app.services import youtube_account

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/admin/youtube-account", tags=["admin"])


class YouTubeAccountStatus(ApiModel):
    status: Literal["unchecked", "working", "signed_out", "age_unverified"]
    linkedAt: str
    checkedAt: Optional[str]


class YouTubeAccountResponse(ApiModel):
    account: Optional[YouTubeAccountStatus]
    """None: no account is linked."""


class LinkYouTubeAccountRequest(BaseModel):
    # The exported cookies.txt, as text.
    cookies: str = Field(max_length=2_000_000)


def _response() -> dict:
    return {"account": youtube_account.get_account()}


@router.get("", response_model=YouTubeAccountResponse)
def get_youtube_account(current_user: User = Depends(require_admin)):
    """Whether an account is linked and what YouTube last made of it."""
    return _response()


@router.put("", response_model=YouTubeAccountResponse)
def link_youtube_account(
    request: LinkYouTubeAccountRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Link an account from its exported cookies, then check it with YouTube.
    It stays linked, as "unchecked", when YouTube can't be asked."""
    # The check takes seconds; don't hold a database connection through it.
    db.close()
    try:
        youtube_account.link_account(request.cookies)
    except ValidationError as e:
        raise HTTPException(status_code=400, detail=e.message)
    try:
        youtube_account.check_account()
    except ServiceError:
        logger.warning("Linked a YouTube account without checking it", exc_info=True)
    return _response()


@router.post("/check", response_model=YouTubeAccountResponse)
def check_youtube_account(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    """Ask YouTube whether the linked account can open age-restricted videos."""
    db.close()
    try:
        youtube_account.check_account()
    except ValidationError as e:
        raise HTTPException(status_code=404, detail=e.message)
    except ServiceError as e:
        raise HTTPException(status_code=502, detail=e.message)
    return _response()


@router.delete("", response_model=YouTubeAccountResponse)
def unlink_youtube_account(current_user: User = Depends(require_admin)):
    """Delete the saved cookies."""
    youtube_account.unlink_account()
    return _response()

"""
The YouTube account downloads sign in with when a video is age-restricted.
"""

from sqlalchemy import Column, DateTime, Integer, String, Text

from .base import Base


class YouTubeAccount(Base):
    """One row at most: the server links a single YouTube account.

    `cookies` signs in as that account, so it never leaves the server: no
    endpoint returns it.
    """

    __tablename__ = "youtube_account"

    id = Column(Integer, primary_key=True)
    # Netscape cookie file text, youtube.com cookies only.
    cookies = Column(Text, nullable=False)
    linked_at = Column(DateTime, nullable=False)
    # A status from app.services.youtube_account.
    status = Column(String, nullable=False)
    # When YouTube last gave the answer in `status`; None while unchecked.
    checked_at = Column(DateTime, nullable=True)

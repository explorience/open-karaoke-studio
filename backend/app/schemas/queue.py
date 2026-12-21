"""
The queue as it goes to clients, over REST and the session WebSocket alike.

Both paths send `services.queue_state.build_queue_state`, so these models are
the one shape of a queue payload.
"""

from typing import List, Literal, Optional

from pydantic import Field

from app.schemas.base import ApiModel
from app.schemas.song import SongStatus


class SongInfo(ApiModel):
    """Song information for queue items"""

    id: str
    title: str
    artist: str
    album: Optional[str] = None
    duration: Optional[float] = None
    coverArt: Optional[str] = None
    syncedLyrics: Optional[str] = None
    plainLyrics: Optional[str] = None
    status: Optional[SongStatus] = None
    """"processed" once it can be sung; "error" when processing failed."""
    lyricsFromTranscript: bool = False
    lyricsHandPicked: bool = False


class QueueItemResponse(ApiModel):
    """Response model for a queue item"""

    id: int
    songId: str
    singer: str
    performerId: Optional[int] = None
    """The roster seat this song belongs to. A phone matches the current item's against
    its own seat to open its controls when its song starts. Null only for rows that
    predate the roster and never had one backfilled."""
    position: int
    addedAt: Optional[str] = None
    song: SongInfo


class TurnPerformer(ApiModel):
    """A performer as the turn payload names them."""

    id: int
    name: str


class TurnResponse(ApiModel):
    """Whose turn it is, as the handoff screen renders it.

    `itemId` points into `upcoming` rather than repeating the item: the body is
    already in the same payload.
    """

    kind: Literal["queued", "empty_seat", "open"]
    """queued: the next person has a song, and `itemId` points at it in `upcoming`.
    empty_seat: it's their turn and they haven't picked yet; the night goes on.
    open: nobody is up (an empty roster, or append mode with an empty queue)."""
    performerId: Optional[int] = None
    performerName: Optional[str] = None
    itemId: Optional[int] = None
    circle: List[TurnPerformer] = Field(default_factory=list)
    """Active performers in seat order, starting with whoever is up. Empty in append
    mode."""


class QueueStateResponse(ApiModel):
    """The whole queue: what's loaded, what's next, and whose turn it is."""

    current: Optional[QueueItemResponse] = None
    upcoming: List[QueueItemResponse]
    items: List[QueueItemResponse]
    turn: TurnResponse

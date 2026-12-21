"""Artist and show responses."""

from typing import List, Optional

from app.schemas.base import ApiModel
from app.schemas.song import PaginationInfo


class ArtistListItem(ApiModel):
    id: int
    name: str
    sortName: str
    """What the name files under: leading article dropped, accents folded,
    lowercased. Computed here so every A-Z list agrees."""
    ownCount: int
    """Songs they're the primary artist on."""
    featuredCount: int
    """Songs they're featured on, listed under "Appears on"."""
    firstLetter: str
    """ "A"-"Z", or "#" for anything else."""
    youtubeMusicArtistId: Optional[str] = None
    """Their YouTube Music channel, when a song was added from search."""
    listed: bool
    """Whether the full list has them. A guest on one artist's songs isn't
    listed; their songs file under that artist."""


class ArtistListResponse(ApiModel):
    artists: List[ArtistListItem]
    pagination: PaginationInfo


class ShowListItem(ApiModel):
    name: str
    sortName: str
    songCount: int
    firstLetter: str


class ShowListResponse(ApiModel):
    shows: List[ShowListItem]


class UpdateArtistResponse(ApiModel):
    id: int
    name: str
    display_name: Optional[str] = None


class DeleteArtistResponse(ApiModel):
    deleted_songs: int
    unlinked_songs: int


class MergeArtistResponse(ApiModel):
    id: int
    name: str
    moved: int
    """Credits moved to the target."""


class SplitArtistCreditsResponse(ApiModel):
    updated: int


class ArtistImageCandidate(ApiModel):
    thumb: str
    uri: str
    title: str


class ArtistImageSearchResponse(ApiModel):
    results: List[ArtistImageCandidate]

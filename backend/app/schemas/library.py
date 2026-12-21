"""Song admin responses: library scans, fingerprints, replacements."""

from typing import List, Literal, Optional

from app.schemas.base import ApiModel


class OrphanedDirectory(ApiModel):
    dir_name: str
    files: List[str]
    total_size_bytes: int


class GhostRecord(ApiModel):
    id: str
    title: str
    artist: str
    date_added: Optional[str] = None


class IncompleteSong(ApiModel):
    id: str
    title: str
    artist: str
    missing_files: List[str]
    has_original: bool
    video_id: Optional[str] = None


class LibraryAuditSummary(ApiModel):
    total_directories: int
    total_db_songs: int
    orphaned_count: int
    ghost_count: int
    incomplete_count: int


class LibraryAuditResponse(ApiModel):
    orphaned_directories: List[OrphanedDirectory]
    ghost_records: List[GhostRecord]
    incomplete_songs: List[IncompleteSong]
    summary: LibraryAuditSummary


class DuplicateSong(ApiModel):
    id: str
    title: str
    artist: str
    date_added: Optional[str] = None
    source: Optional[str] = None


class DuplicatesResponse(ApiModel):
    clusters: List[List[DuplicateSong]]
    total_clusters: int
    total_duplicates: int


class BulkDeleteResponse(ApiModel):
    deleted: int
    skipped: int


class FingerprintCandidate(ApiModel):
    score: float
    recordingId: str
    title: Optional[str] = None
    artist: Optional[str] = None
    album: Optional[str] = None
    year: Optional[int] = None
    releaseType: Optional[str] = None


class FingerprintLookupResponse(ApiModel):
    candidates: List[FingerprintCandidate]


class FingerprintAppliedResponse(ApiModel):
    status: Literal["applied"]


class FingerprintSkippedResponse(ApiModel):
    status: Literal["skipped"]


class FingerprintDispatchedResponse(ApiModel):
    taskId: str
    status: Literal["dispatched"]


class VocalRangeResponse(ApiModel):
    vocal_range_low: Optional[str] = None
    vocal_range_high: Optional[str] = None
    vocal_range_label: Optional[str] = None
    """Why there's no sung range ("rapped", ...)."""


class MusicBrainzCredit(ApiModel):
    name: str
    role: Literal["primary", "featured"]
    musicbrainzId: Optional[str] = None


class MusicBrainzRecording(ApiModel):
    score: float
    """0-1."""
    recordingId: str
    title: str
    artist: str
    primaryArtist: str
    featuredArtists: List[str]
    artistCredits: List[MusicBrainzCredit]
    album: str
    releaseDate: str
    duration: Optional[int] = None
    """Milliseconds."""


class MusicBrainzSearchResponse(ApiModel):
    results: List[MusicBrainzRecording]

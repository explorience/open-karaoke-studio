"""Admin responses: overview, batch jobs, and the by-ear comparison pages."""

from typing import Annotated, Any, Dict, List, Literal, Optional, Tuple, Union

from pydantic import Field

from app.schemas.base import ApiModel, stored
from app.schemas.lyrics import InstrumentalInterval, WordTimestamp

JobKind = Literal[
    "duration",
    "loudness",
    "singing_map",
    "vocal_range",
    "song_albums",
    "album_art_videos",
    "audio_source",
    "fingerprint",
    "artist_images",
    "artist_credits",
    "lyrics_alignment",
    "long_lyric_lines",
    "lrc_offset",
    "lyrics_heard",
    "redo_ai_lyrics",
]
ScanKind = Literal["disk_check", "metadata_scan", "duplicates"]
RunMode = Literal[
    "missing",
    "repair",
    "retime",
    "retime_old",
    "options",
    "retry",
    "all",
    "preview",
    "apply",
]
RunStatus = Literal[
    "queued",
    "running",
    "interrupted",
    "pausing",
    "paused",
    "done",
    "failed",
    "cancelled",
]


# ---------------------------------------------------------------------------
# Batch jobs
# ---------------------------------------------------------------------------


class Coverage(ApiModel):
    have: int
    of: int


class BatchRunBase(ApiModel):
    id: int
    mode: stored(*RunMode.__args__)  # type: ignore[valid-type,attr-defined]
    status: RunStatus
    """ "interrupted": the worker stopped mid-run; it carries on when the
    worker starts. "pausing": Pause was pressed; it stops after the song it's
    on. "paused": stopped by Pause, GPU memory given back; it waits for
    Resume."""
    total: Optional[int] = None
    """Null until the task has looked at what it covers."""
    done: int
    failed: int
    crashed: List[Union[str, int]]
    """Ids counted in `failed` because the worker died on them; the run
    skipped them when it resumed."""
    error: Optional[str] = None
    issues: Optional[int] = None
    """Hand-run scans only: how many problems the scan found."""
    waiting: Optional[int] = None
    """A run that queued one job per song and waits on them (lyrics
    alignment): how many haven't finished. Null for any other run."""
    hasReport: bool
    """A finished run that saved a report (the artist credits rebuild)."""
    createdAt: Optional[str] = None
    startedAt: Optional[str] = None
    finishedAt: Optional[str] = None


class BatchRunResponse(BatchRunBase):
    kind: JobKind


class ScanRunResponse(BatchRunBase):
    """A finished hand-run scan, recorded the way batch runs are."""

    kind: ScanKind


class BatchJobResponse(ApiModel):
    kind: JobKind
    modes: List[RunMode]
    canPause: bool
    """False for a job that does its work in one go (the credits rebuild)."""
    coverage: Coverage
    modeCounts: Dict[str, int]
    """How many songs (or artists) a run in each mode would work through."""
    repairReasons: Optional[Dict[str, int]] = None
    """Lyrics alignment only."""
    lastRun: Optional[BatchRunResponse] = None
    activeRun: Optional[BatchRunResponse] = None


class BatchJobsResponse(ApiModel):
    jobs: List[BatchJobResponse]


class BatchRunsResponse(ApiModel):
    runs: List[BatchRunResponse]


class BatchRunChangedResponse(ApiModel):
    run: BatchRunResponse


class QueueWorkers(ApiModel):
    queue: str
    workers: List[str]


class WorkerStatusResponse(ApiModel):
    brokerReachable: bool
    workers: List[str]
    queues: List[QueueWorkers]


# The artist credits rebuild's report, stored with the run it came from.


class ReportCredit(ApiModel):
    name: str
    role: Literal["primary", "featured"]


class ReportSong(ApiModel):
    songId: str
    title: str
    artist: str
    credits: List[ReportCredit]


class ReportSongs(ApiModel):
    count: int
    songs: List[ReportSong]


class LibraryNumbers(ApiModel):
    """The numbers the artist credits rebuild counts, before and after."""

    songs: int
    songsWithRecording: int
    artists: int
    artistsLinked: int
    artistsLinkedToNothing: int
    featuredOnly: int
    featuredOnlyOnOneSong: int
    groupedGuestCredits: int
    featInTitle: int
    aliases: int
    songsWithShow: Optional[int] = None
    """Null in reports saved before shows were part of the run."""


CreditSource = stored("recording", "parsed")
MergeReason = stored("musicbrainz", "spelling")


class ChangedCredits(ApiModel):
    songId: str
    title: str
    artist: str
    confirmed: bool
    source: CreditSource
    before: List[ReportCredit]
    after: List[ReportCredit]


class ReportCredits(ApiModel):
    counts: Dict[str, int]
    changed: List[ChangedCredits]


class ReportMerge(ApiModel):
    from_: str = Field(alias="from")
    into: str
    reason: MergeReason
    credits: int


class ReportRename(ApiModel):
    from_: str = Field(alias="from")
    to: str


class ReportDeleted(ApiModel):
    count: int
    names: List[str]


class ChangedShow(ApiModel):
    songId: str
    title: str
    artist: str
    before: Optional[str] = None
    after: Optional[str] = None


class ReportShows(ApiModel):
    counts: Dict[str, int]
    changed: List[ChangedShow]


class ArtistCreditsReport(ApiModel):
    """What an artist credits run changed, or would change in a preview."""

    mode: Literal["preview", "apply"]
    before: LibraryNumbers
    after: LibraryNumbers
    songs: ReportCredits
    merges: List[ReportMerge]
    renames: List[ReportRename]
    deleted: ReportDeleted
    unsure: ReportSongs
    disagree: ReportSongs
    shows: Optional[ReportShows] = None
    """Null in reports saved before shows were part of the run."""


class RunReportResponse(ApiModel):
    run: BatchRunResponse
    report: ArtistCreditsReport


# ---------------------------------------------------------------------------
# Overview
# ---------------------------------------------------------------------------


class AcoustIdCounts(ApiModel):
    suggested: int
    ambiguous: int
    noMatch: int
    failed: int


class NeedsYou(ApiModel):
    lyricsReports: int
    acoustid: AcoustIdCounts
    failedSongs: int
    alignmentRepair: int


class OverviewJob(ApiModel):
    kind: JobKind
    coverage: Coverage
    activeRun: Optional[BatchRunResponse] = None


class WeekCount(ApiModel):
    start: str
    count: int


class RecentSong(ApiModel):
    id: str
    title: str
    artist: str
    status: str
    dateAdded: str


class SongsAdded(ApiModel):
    weeks: List[WeekCount]
    """12 weeks, oldest first; the last is the past seven days."""
    recent: List[RecentSong]


class ScanRuns(ApiModel):
    """Each scan's last finished run; null if it has never run."""

    disk_check: Optional[ScanRunResponse] = None
    metadata_scan: Optional[ScanRunResponse] = None
    duplicates: Optional[ScanRunResponse] = None


class AdminOverviewResponse(ApiModel):
    librarySize: int
    """Songs guests can see: everything but failed ones."""
    needsYou: NeedsYou
    jobs: List[OverviewJob]
    songsAdded: SongsAdded
    scans: ScanRuns


# ---------------------------------------------------------------------------
# Compare breaks
# ---------------------------------------------------------------------------

Span = Tuple[float, float]
BreakCheckAnswer = Literal[
    "map_right",
    "today_right",
    "both_wrong",
    "either_fine",
    "bar_fine",
    "no_bar",
    "lyrics_match",
    "lyrics_dont_match",
    "lyrics_wrong",
]


class SingingMapSongRow(ApiModel):
    songId: str
    title: str
    artist: str
    measured: bool
    """False until the singing map is measured (the page measures on open)."""
    hasWordTiming: bool
    wordGapBreaks: int
    """Breaks the TV shows today, from gaps between aligned words."""
    mapBreaks: Optional[int] = None
    """Breaks from the singing map; null until measured."""
    disagreements: Optional[int] = None
    """Breaks the two methods don't agree on; null until measured."""
    toCheck: int
    """Moments still to listen to (breaks both agree on don't count)."""
    answers: List[BreakCheckAnswer]
    """Answers given about the moments it shows now."""
    skipped: bool
    """Its lyrics don't fit the song, so its moments can't be judged."""
    sample: Optional[
        Literal["test_song", "differ", "no_word_timing", "no_breaks_today"]
    ] = None
    """Why it's in the fixed set of songs to check by ear, or null."""


class SingingMapSongsResponse(ApiModel):
    songs: List[SingingMapSongRow]
    tally: Dict[str, int]


class SingingMapLine(ApiModel):
    index: int
    """The line's index in the LRC, blank lines included."""
    start: float
    end: float
    text: str
    timed: bool
    """Start and end come from word timing, not the LRC timestamps."""


class MomentBase(ApiModel):
    key: str
    """Identifies the moment by its exact times; answers are saved by it."""
    start: float
    end: float
    answer: Optional[BreakCheckAnswer] = None


class BreakMoment(MomentBase):
    kind: Literal["break"]
    map: Optional[Span] = None
    """The map's version of the break; null when it found none here."""
    wordGaps: Optional[Span] = None
    """The word gaps' version; null when they found none here."""
    agree: bool
    """Both found it and their ends are within 1.5 s."""


class BackingOnlyMoment(MomentBase):
    kind: Literal["backing_only"]
    onScreen: bool
    """A lyric line is on screen meanwhile, so this isn't a break."""
    lineText: Optional[str] = None
    """Every line shown during it, joined with " / "."""
    screen: Optional[Span] = None
    """The part with lyrics on screen: first shown line to last."""


BreaksMoment = Annotated[
    Union[BreakMoment, BackingOnlyMoment], Field(discriminator="kind")
]


class SingingMapSongResponse(ApiModel):
    songId: str
    title: str
    artist: str
    duration: Optional[float] = None
    measured: bool
    measuredAt: Optional[str] = None
    params: Optional[Dict[str, Any]] = None
    hasWordTiming: bool
    skipped: bool
    """Its lyrics don't fit the song, so its moments can't be judged."""
    lead: List[Span]
    backing: Optional[List[Span]] = None
    """Null: the song has no backing vocals track."""
    backingOnScreen: List[Span]
    """Backing singing while a line is on screen: counted as singing."""
    lines: List[SingingMapLine]
    mapBreaks: Optional[List[InstrumentalInterval]] = None
    wordGapBreaks: List[InstrumentalInterval]
    moments: Optional[List[BreaksMoment]] = None


# ---------------------------------------------------------------------------
# Compare word timing
# ---------------------------------------------------------------------------

WordTimingAnswerName = Literal["b_right", "a_right", "both_wrong", "cant_tell"]


class KeyLabel(ApiModel):
    key: str
    label: str


class WordTimingExperiment(ApiModel):
    id: str
    name: str
    description: str
    a: KeyLabel
    b: KeyLabel
    groups: List[KeyLabel]
    """Kinds of test song, in the order to check them."""
    compareEnds: bool
    samplePerPart: Optional[int] = None


class WordTimingExperimentsResponse(ApiModel):
    experiments: List[WordTimingExperiment]


class TimingSideSummary(ApiModel):
    bad: Optional[int] = None
    """Lines bad by the sweep's rules (crammed or a held last word)."""
    lines: Optional[int] = None
    meanScore: Optional[float] = None


class WordTimingSongRow(ApiModel):
    songId: str
    title: str
    artist: str
    group: Optional[str] = None
    a: TimingSideSummary
    b: TimingSideSummary
    moments: int
    """Lines whose timing differs enough to hear."""
    answered: int


class WordTimingSongsResponse(ApiModel):
    experiment: WordTimingExperiment
    songs: List[WordTimingSongRow]
    tally: Dict[str, int]


class WordTimingMoment(ApiModel):
    """A line whose two timings differ, with both sets of words."""

    key: str
    lineIndex: int
    start: float
    end: float
    meanShift: Optional[float] = None
    """Average distance between the two timings' word starts; null when the
    two have different words."""
    a: List[WordTimestamp]
    b: List[WordTimestamp]
    answer: Optional[WordTimingAnswerName] = None


class WordTimingSongResponse(ApiModel):
    songId: str
    title: str
    artist: str
    group: Optional[str] = None
    moments: List[WordTimingMoment]


# ---------------------------------------------------------------------------
# Check vocal range
# ---------------------------------------------------------------------------

VocalRangeMomentAnswer = Literal[
    "right",
    "octave_high",
    "octave_low",
    "wrong_note",
    "not_singer",
    "no_note",
    "screamed",
    "cant_tell",
]
VocalRangeSongKind = Literal["sung", "mixed", "rapped", "spoken", "instrumental"]


class RangeMethod(ApiModel):
    method: str
    setting: str
    """The pitch track it reads."""
    description: str


class RangeResult(ApiModel):
    low: Optional[str] = None
    high: Optional[str] = None
    label: Optional[str] = None
    """Set instead of a range when the method says there's no sung range."""


class NoteRange(ApiModel):
    low: str
    high: Optional[str] = None


class VocalRangeSongRow(ApiModel):
    songId: str
    title: str
    artist: str
    group: str
    stored: Optional[NoteRange] = None
    """What the app stores today."""
    results: Dict[str, Optional[RangeResult]]
    """Each method's answer, by method name; null where it has no result."""
    moments: int
    """Primary moments of the methods asked for, and how many are answered."""
    answered: int
    kind: Optional[VocalRangeSongKind] = None
    referenceKind: Optional[str] = None
    """What kind of song the reference set says it is."""


class VocalRangeSongsResponse(ApiModel):
    methods: List[RangeMethod]
    """The methods asked for."""
    allMethods: List[RangeMethod]
    """Every method the benchmark has run."""
    groups: List[KeyLabel]
    songs: List[VocalRangeSongRow]
    verdicts: Dict[str, Dict[str, int]]
    """Per method, how its ends were judged so far."""
    kinds: Dict[str, int]


class RangeMomentSets(ApiModel):
    method: str
    end: Literal["low", "high"]
    rank: int
    """0 is that end's longest moment."""


class PitchContour(ApiModel):
    start: float
    end: float
    points: List[Tuple[float, float, int]]
    """[time, MIDI note, confident 0/1] per voiced frame."""


class RangeMoment(ApiModel):
    """A stretch of the lead a method says sets one end of the range."""

    key: str
    note: str
    midi: int
    start: float
    duration: float
    setting: str
    sets: List[RangeMomentSets]
    """Which methods it sets an end for."""
    primary: bool
    """Rank 0 for some method: it decides that end. The rest stand in when it
    can't be told by ear."""
    answer: Optional[VocalRangeMomentAnswer] = None
    contour: Optional[PitchContour] = None
    """The pitch track around it."""


class SheetMusicReference(ApiModel):
    low: Optional[str] = None
    high: Optional[str] = None
    kind: Optional[str] = None
    confidence: Optional[str] = None
    source: Optional[str] = None
    url: Optional[str] = None
    notes: Optional[str] = None


class EndVerdicts(ApiModel):
    low: Optional[VocalRangeMomentAnswer] = None
    high: Optional[VocalRangeMomentAnswer] = None


class RangeMethodResult(RangeMethod):
    result: Optional[RangeResult] = None
    verdicts: EndVerdicts


class VocalRangeSongResponse(ApiModel):
    songId: str
    title: str
    artist: str
    group: str
    stored: Optional[NoteRange] = None
    reference: Optional[SheetMusicReference] = None
    kind: Optional[VocalRangeSongKind] = None
    methods: List[RangeMethodResult]
    moments: List[RangeMoment]


# ---------------------------------------------------------------------------
# Compare bitrates
# ---------------------------------------------------------------------------

BitrateStem = Literal["instrumental", "vocals", "backing_vocals"]


class TrialTally(ApiModel):
    right: int
    wrong: int
    cant_tell: int


class BitrateCompareSong(ApiModel):
    songId: str
    title: str
    artist: str
    duration: float
    stems: List[BitrateStem]
    """The stems that have all three versions."""
    trials: TrialTally


class TrialsByStem(ApiModel):
    instrumental: TrialTally
    vocals: TrialTally
    backing_vocals: TrialTally


class BitrateCompareResponse(ApiModel):
    songs: List[BitrateCompareSong]
    trials: TrialTally
    trialsByStem: TrialsByStem

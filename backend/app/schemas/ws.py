"""
Every message on the two WebSockets, both ways.

The endpoints in `app/ws` build and parse these models, and the frontend's
types are generated from them (`scripts/export_api_schema.py`), so a message
has one definition.
"""

from typing import Annotated, List, Literal, Optional, Union

from pydantic import BaseModel, Field, RootModel, StrictBool

from app.schemas.base import ApiModel
from app.schemas.job import JobData
from app.schemas.queue import QueueStateResponse

# ---------------------------------------------------------------------------
# Session state
# ---------------------------------------------------------------------------


class PerformanceControls(ApiModel):
    """What any device in the session may change: the mix and the lyrics."""

    vocal_volume: float = 0.0
    """0-1, like every volume. Songs start with the lead vocal off."""
    backing_vocal_volume: float = 1.0
    instrumental_volume: float = 1.0
    headphones_volume: Optional[float] = None
    """The lead vocal in the singer's headphones. Null until the stage reports a
    headphones output, so phones hide the control."""
    lyrics_size: Literal["small", "medium", "large"] = "medium"
    lyrics_offset: float = 0
    """Milliseconds."""


class PerformanceState(PerformanceControls):
    """A session's live state. Playback is the host's to change."""

    current_time: float = 0
    """Seconds."""
    duration: float = 0
    is_playing: bool = False
    current_song_id: Optional[str] = None
    is_ready: bool = False
    """The stage has the song's audio loaded."""


PerformanceControlName = Literal[
    "vocal_volume",
    "backing_vocal_volume",
    "instrumental_volume",
    "headphones_volume",
    "lyrics_size",
    "lyrics_offset",
]
ControlValue = Union[float, str, None]

LyricsOptionsMode = Literal["words", "timing"]
"""words: options with other words. timing: the same words timed other ways."""


class PerformerPresence(ApiModel):
    """Whether a singer's phone is open.

    Keyed by roster seat, never by device: device ids are the session
    credential, so they are never broadcast. Only seats with a phone linked
    appear: a walk-up the host typed in has no phone to open.
    """

    performerId: int
    connected: bool
    """At least one of the phone's pages has a live socket."""
    visible: bool
    """At least one of them is on screen, not backgrounded or locked."""
    onControls: bool
    """One of them is on screen and showing the performance controls."""


# ---------------------------------------------------------------------------
# /ws/session/{session_id}, server to client
# ---------------------------------------------------------------------------


class SessionConnectedMessage(ApiModel):
    """The greeting, once the server has let the device in."""

    type: Literal["session_connected"] = "session_connected"
    session_id: str
    device_id: str
    """This socket's own id, not the session member's device id."""
    is_session_owner: bool
    performance_state: PerformanceState
    presence: List[PerformerPresence]


class SessionEndedMessage(ApiModel):
    type: Literal["session_ended"] = "session_ended"
    reason: str


class AuthFailedMessage(ApiModel):
    type: Literal["auth_failed"] = "auth_failed"
    reason: str


class PermissionDeniedMessage(ApiModel):
    """The server refused a message: not this device's to send, or malformed."""

    type: Literal["permission_denied"] = "permission_denied"
    action: str
    """The refused message's type."""
    reason: str


class PlayerStateMessage(ApiModel):
    """The session's whole state, named after what changed it."""

    type: Literal[
        "performance_state",
        "song_loaded",
        "song_ready",
        "song_failed",
        "playback_play",
        "playback_pause",
        "reset_player_state",
    ]
    state: PerformanceState


class ControlUpdatedMessage(ApiModel):
    type: Literal["control_updated"] = "control_updated"
    control: PerformanceControlName
    value: ControlValue


class PlaybackRestartMessage(ApiModel):
    """The host asked the stage to start the song over."""

    type: Literal["playback_restart"] = "playback_restart"


class QueueJoinedMessage(ApiModel):
    type: Literal["queue_joined"] = "queue_joined"
    room: str


class QueueUpdatedMessage(QueueStateResponse):
    """The queue changed. The same payload `GET /api/karaoke-queue` returns."""

    type: Literal["queue_updated"] = "queue_updated"


class RosterUpdatedMessage(ApiModel):
    """Someone joined, left or came back: the roster list is stale."""

    type: Literal["roster_updated"] = "roster_updated"
    name: str


class PresenceUpdatedMessage(ApiModel):
    """Whose phones are open. Sent to the whole room."""

    type: Literal["presence_updated"] = "presence_updated"
    performers: List[PerformerPresence]


class PresenceAcknowledgedMessage(ApiModel):
    """The reply to a device's own `presence` report."""

    type: Literal["presence_acknowledged"] = "presence_acknowledged"
    performer_id: Optional[int]
    """The roster seat this device is; null when it has none."""


StageRole = Literal["active", "standby"]
"""active: this tab is the stage and plays the songs. standby: another one is."""


class StageRoleMessage(ApiModel):
    """Whether this tab is the stage. Sent to stage tabs only, on every change."""

    type: Literal["stage_role"] = "stage_role"
    role: StageRole
    stage_connected: bool
    """False while the stage's own tab is away and its place is being kept."""


class LyricsChangedMessage(ApiModel):
    """A song shows other lyrics now."""

    type: Literal["lyrics_changed"] = "lyrics_changed"
    song_id: str


class LyricsOptionsOpenedMessage(ApiModel):
    """Someone asked the TV to open the lyrics options panel."""

    type: Literal["lyrics_options_opened"] = "lyrics_options_opened"
    mode: LyricsOptionsMode


class LyricsOptionsClosedMessage(ApiModel):
    type: Literal["lyrics_options_closed"] = "lyrics_options_closed"


class SessionServerMessage(
    RootModel[
        Union[
            SessionConnectedMessage,
            SessionEndedMessage,
            AuthFailedMessage,
            PermissionDeniedMessage,
            PlayerStateMessage,
            ControlUpdatedMessage,
            PlaybackRestartMessage,
            QueueJoinedMessage,
            QueueUpdatedMessage,
            RosterUpdatedMessage,
            PresenceUpdatedMessage,
            PresenceAcknowledgedMessage,
            StageRoleMessage,
            LyricsChangedMessage,
            LyricsOptionsOpenedMessage,
            LyricsOptionsClosedMessage,
        ]
    ]
):
    """What the server sends on `/ws/session/{session_id}`."""


# ---------------------------------------------------------------------------
# /ws/session/{session_id}, client to server
# ---------------------------------------------------------------------------


class SessionAuthenticateMessage(ApiModel):
    """The opening message. Nothing else is read until it passes."""

    type: Literal["authenticate"]
    device_id: Optional[str] = None
    """The session member's id, from joining or creating the session."""
    token: Optional[str] = None
    """The host's account token."""
    remote: bool = False
    """The host's Live page: the token alone lets it in."""


class PresenceMessage(ApiModel):
    type: Literal["presence"]
    visible: StrictBool
    """The page is on screen."""
    on_controls: StrictBool = False
    """The page is the performance controls."""


class UpdatePerformanceControlMessage(ApiModel):
    type: Literal["update_performance_control"]
    control: PerformanceControlName
    value: ControlValue


class UpdatePlayerStateMessage(ApiModel):
    type: Literal["update_player_state"]
    isPlaying: Optional[bool] = None
    currentTime: Optional[float] = None
    duration: Optional[float] = None


class SongProgressMessage(ApiModel):
    """The stage loaded a song, or has it ready to play."""

    type: Literal["song_loaded", "song_ready"]
    songId: Optional[str] = None
    duration: Optional[float] = None
    currentTime: Optional[float] = None
    isPlaying: Optional[bool] = None
    isReady: Optional[bool] = None
    """Left out, `song_ready` means ready and `song_loaded` means not yet."""


class SongFailedMessage(ApiModel):
    """The stage couldn't load the song: its turn goes back to the singer."""

    type: Literal["song_failed"]
    songId: Optional[str] = None


class ClaimStageMessage(ApiModel):
    """This tab opened `/stage`. Answered with `stage_role`."""

    type: Literal["claim_stage"]
    stage_id: str = Field(min_length=1, max_length=64)
    """The tab's own id, the same after a reload."""
    last_role: Optional[StageRole] = None
    """What this page was last told, so a restarted server gives the stage back."""
    take: bool = False
    """Someone asked to move the stage here."""


class OpenLyricsOptionsMessage(ApiModel):
    type: Literal["open_lyrics_options"]
    mode: LyricsOptionsMode


class SessionCommandMessage(ApiModel):
    """A message that is only its type."""

    type: Literal[
        "join_performance",
        "join_queue_room",
        "request_queue_update",
        "playback_play",
        "playback_pause",
        "playback_restart",
        "reset_player_state",
        "close_lyrics_options",
        "release_stage",
    ]


class SessionClientMessage(
    RootModel[
        Annotated[
            Union[
                SessionAuthenticateMessage,
                PresenceMessage,
                UpdatePerformanceControlMessage,
                UpdatePlayerStateMessage,
                SongProgressMessage,
                SongFailedMessage,
                ClaimStageMessage,
                OpenLyricsOptionsMessage,
                SessionCommandMessage,
            ],
            Field(discriminator="type"),
        ]
    ]
):
    """What a client sends on `/ws/session/{session_id}`."""


# ---------------------------------------------------------------------------
# /ws/jobs
# ---------------------------------------------------------------------------


class JobsConnectedMessage(ApiModel):
    type: Literal["connected"] = "connected"
    status: str = "connected"


class JobsSubscribedMessage(ApiModel):
    type: Literal["subscribed"] = "subscribed"
    status: str = "subscribed to job updates"


class JobsUnsubscribedMessage(ApiModel):
    type: Literal["unsubscribed"] = "unsubscribed"
    status: str = "unsubscribed from job updates"


class JobsListMessage(ApiModel):
    """Every song job still in flight."""

    type: Literal["jobs_list"] = "jobs_list"
    jobs: List[JobData]


class JobMessage(ApiModel):
    """One job changed."""

    type: Literal[
        "job_created", "job_updated", "job_completed", "job_failed", "job_cancelled"
    ]
    job: JobData


class JobsErrorMessage(ApiModel):
    type: Literal["error"] = "error"
    message: str


class JobsServerMessage(
    RootModel[
        Union[
            AuthFailedMessage,
            JobsConnectedMessage,
            JobsSubscribedMessage,
            JobsUnsubscribedMessage,
            JobsListMessage,
            JobMessage,
            JobsErrorMessage,
        ]
    ]
):
    """What the server sends on `/ws/jobs`."""


class JobsAuthenticateMessage(ApiModel):
    """The opening message: an account token, a session membership, or both."""

    type: Literal["authenticate"]
    token: Optional[str] = None
    session_id: Optional[str] = None
    device_id: Optional[str] = None


class JobsCommandMessage(ApiModel):
    """A message that is only its type."""

    type: Literal["subscribe_to_jobs", "unsubscribe_from_jobs", "request_jobs_list"]


class JobsClientMessage(
    RootModel[
        Annotated[
            Union[JobsAuthenticateMessage, JobsCommandMessage],
            Field(discriminator="type"),
        ]
    ]
):
    """What a client sends on `/ws/jobs`."""


SERVER_MESSAGES: List[type[BaseModel]] = [SessionServerMessage, JobsServerMessage]
CLIENT_MESSAGES: List[type[BaseModel]] = [SessionClientMessage, JobsClientMessage]

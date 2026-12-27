"""
Session-specific WebSocket endpoints for Open Karaoke Studio

Handles WebSocket connections that are scoped to specific karaoke sessions.
The unified session endpoint covers performance controls, player state, and queue management.
"""

import asyncio
import json
import logging
import secrets
from typing import Any, Dict, NamedTuple, Optional, Set, Tuple

from fastapi import WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from app.db.database import get_db_session
from app.db.models import KaraokeSession, SessionPlaybackState, User
from app.schemas.ws import (
    AuthFailedMessage,
    ClaimStageMessage,
    ControlUpdatedMessage,
    LyricsOptionsClosedMessage,
    LyricsOptionsOpenedMessage,
    OpenLyricsOptionsMessage,
    PerformanceControls,
    PerformanceState,
    PermissionDeniedMessage,
    PlaybackRestartMessage,
    PlayerStateMessage,
    PresenceAcknowledgedMessage,
    PresenceMessage,
    QueueJoinedMessage,
    SessionAuthenticateMessage,
    SessionClientMessage,
    SessionConnectedMessage,
    SongProgressMessage,
    UpdatePerformanceControlMessage,
    UpdatePlayerStateMessage,
)
from app.services import turn_service
from app.services.auth_service import verify_token
from app.services.performance_history_service import record_finished_if_due
from app.services.session_service import deactivate_session, find_session_member
from app.utils.clock import utc_now

from .connection_manager import SessionConnectionManager
from .presence import (
    broadcast_presence_update,
    build_performer_presence,
    find_linked_performer_id,
)
from .queue import broadcast_queue_update, load_queue_payload
from .stage import claim_stage, clear_stage, is_waiting_for_stage, leave_stage

logger = logging.getLogger(__name__)

# Each session's live state. Any member may change the PerformanceControls half
# (performer phones send them from /controls); the rest is playback, which only the
# session owner may change, through the player messages.
session_performance_states: Dict[str, PerformanceState] = {}

# Messages only the session owner may send
HOST_ONLY_MESSAGES = frozenset(
    {
        "update_player_state",
        "playback_play",
        "playback_pause",
        "playback_restart",
        "reset_player_state",
        "song_loaded",
        "song_ready",
        "song_failed",
        "claim_stage",
        "release_stage",
    }
)

# What only the stage's player reports. Ignored from a stage tab that isn't the
# stage: a report it sent while the stage moved away would overwrite the new one's.
STAGE_REPORTS = frozenset(
    {"update_player_state", "song_loaded", "song_ready", "song_failed"}
)

# Session-level locks to prevent race conditions during disconnect/cleanup
session_cleanup_locks = {}

# Pending host-disconnect termination tasks (cancelled on host reconnect)
# Grace period: 30 seconds before session is destroyed after host disconnects
HOST_DISCONNECT_GRACE_SECONDS = 30

# How long a new connection has to send its `authenticate` message before it is dropped
AUTH_TIMEOUT_SECONDS = 10
session_termination_tasks: Dict[str, asyncio.Task] = {}

# Open owner connections per session. A host can be signed in on several devices at
# once (the stage plus their phone), and each one is an owner connection - the session
# only ends when the last of them goes away.
session_owner_connections: Dict[str, Set[str]] = {}

# Open remote controls per session: the host's admin Live page. They have the owner's
# rights but aren't the stage. One that is open keeps the session going while the stage
# is away; closing it only starts the grace period if the stage has left
# (`sessions_without_stage`). After a server restart that isn't known until the stage
# is back, so closing the page before then ends nothing.
session_remote_connections: Dict[str, Set[str]] = {}
sessions_without_stage: Set[str] = set()


def _register_owner_connection(session_id: str, ws_connection_id: str) -> None:
    session_owner_connections.setdefault(session_id, set()).add(ws_connection_id)


def _release_owner_connection(session_id: str, ws_connection_id: str) -> bool:
    """Forget an owner connection. Returns True if no owner connection is left open."""
    owners = session_owner_connections.get(session_id)
    if owners is None:
        return True
    owners.discard(ws_connection_id)
    if owners:
        return False
    del session_owner_connections[session_id]
    return True


def _release_remote_connection(session_id: str, ws_connection_id: str) -> None:
    remotes = session_remote_connections.get(session_id)
    if remotes is None:
        return
    remotes.discard(ws_connection_id)
    if not remotes:
        del session_remote_connections[session_id]


def _nobody_runs_the_session(session_id: str) -> bool:
    """The stage left, and no host device or remote control is still open."""
    return (
        session_id in sessions_without_stage
        and session_id not in session_owner_connections
        and session_id not in session_remote_connections
    )


def get_session_cleanup_lock(session_id: str) -> asyncio.Lock:
    """Get or create cleanup lock for a specific session."""
    if session_id not in session_cleanup_locks:
        session_cleanup_locks[session_id] = asyncio.Lock()
    return session_cleanup_locks[session_id]


def resolve_host_claim(token: str, session_id: str) -> Tuple[bool, Optional[str]]:
    """
    Resolve a JWT against the owner of a session.

    Host authority comes from the authenticated user (KaraokeSession.host_user_id), never
    from a device token - device ids are handed out by unauthenticated endpoints and cannot
    be trusted as credentials.

    Returns (is_session_owner, error). `error` is None when the token itself is valid;
    `is_session_owner` is False for a valid token belonging to someone who does not own
    this session.
    """
    payload = verify_token(token)
    if payload is None:
        return False, "invalid_token"

    user_id = payload.get("sub")
    if user_id is None:
        return False, "invalid_token_payload"

    try:
        user_id = int(user_id)
    except (TypeError, ValueError):
        return False, "invalid_token_payload"

    with get_db_session() as db:
        # A signed token is not enough - the account must still exist, so a deleted
        # user's unexpired token cannot retain host authority.
        if db.query(User).filter(User.id == user_id).first() is None:
            return False, "user_not_found"

        session = (
            db.query(KaraokeSession)
            .filter(KaraokeSession.session_id == session_id)
            .first()
        )
        if session is None:
            return False, "session_not_found"
        if session.host_user_id is None:
            return False, "session_has_no_host"

        return user_id == session.host_user_id, None


def get_session_performance_state(session_id: str) -> PerformanceState:
    """Get or create performance state for a specific session."""
    return session_performance_states.setdefault(session_id, PerformanceState())


def load_persisted_playback_state(session_id: str) -> Optional[dict]:
    """The session's persisted playback state, as plain data, or None.

    Blocking: async code runs it with `asyncio.to_thread`, then applies it to the
    in-memory state with `hydrate_session_performance_state`.
    """
    with get_db_session() as db:
        playback_state = (
            db.query(SessionPlaybackState)
            .filter(SessionPlaybackState.session_id == session_id)
            .first()
        )
        if not playback_state:
            return None
        return {
            "is_playing": playback_state.is_playing,
            "current_time": playback_state.current_time,
            "duration": playback_state.duration,
            "current_song_id": playback_state.current_song_id,
            "is_ready": playback_state.is_ready,
        }


def hydrate_session_performance_state(session_id: str, persisted: Optional[dict]):
    """Hydrate in-memory performance state from persisted playback state."""
    if persisted is not None:
        state = get_session_performance_state(session_id)
        session_performance_states[session_id] = state.model_copy(update=persisted)


def persist_session_playback_state(
    session_id: str,
    *,
    is_playing: Optional[bool] = None,
    current_time: Optional[float] = None,
    duration: Optional[float] = None,
    current_song_id: Optional[str] = None,
    is_ready: Optional[bool] = None,
) -> bool:
    """Persist playback state updates for a session.

    Returns whether the turn moved, so the caller can send the queue again.
    """
    turn_moved = False
    with get_db_session() as db:
        playback_state = (
            db.query(SessionPlaybackState)
            .filter(SessionPlaybackState.session_id == session_id)
            .first()
        )

        if not playback_state:
            playback_state = SessionPlaybackState(session_id=session_id)
            db.add(playback_state)
            db.flush()

        if is_playing is not None:
            playback_state.is_playing = is_playing
        if current_time is not None:
            playback_state.current_time = current_time
        if duration is not None:
            playback_state.duration = duration
        if current_song_id is not None:
            playback_state.current_song_id = current_song_id
        if is_ready is not None:
            playback_state.is_ready = is_ready

        # Playing once it's ready is what makes the loaded song count as sung
        # at all. /play clears is_ready, so the song it replaced can't do this.
        if (
            playback_state.is_playing
            and playback_state.is_ready
            and not playback_state.started
        ):
            playback_state.started = True
            session = (
                db.query(KaraokeSession)
                .filter(KaraokeSession.session_id == session_id)
                .first()
            )
            if session is not None:
                turn_moved = turn_service.retake_turn(db, session, playback_state)
                if turn_moved:
                    logger.info(
                        "Session %s: the song played after all (Try Again), "
                        "turn taken again",
                        session_id,
                    )

        if current_time is not None:
            record_finished_if_due(db, playback_state)

        db.commit()
    return turn_moved


def record_song_failed(session_id: str) -> bool:
    """The stage couldn't load the song's audio: it isn't ready, and its turn
    goes back to the singer (see `turn_service.give_back_turn`). Returns
    whether the turn moved."""
    with get_db_session() as db:
        playback_state = (
            db.query(SessionPlaybackState)
            .filter(SessionPlaybackState.session_id == session_id)
            .first()
        )
        session = (
            db.query(KaraokeSession)
            .filter(KaraokeSession.session_id == session_id)
            .first()
        )
        if playback_state is None or session is None:
            return False
        playback_state.is_ready = False
        playback_state.is_playing = False
        turn_moved = turn_service.give_back_turn(db, session, playback_state)
        db.commit()
        logger.warning(
            "Session %s: the stage couldn't load the song (queue item %s)%s",
            session_id,
            playback_state.current_queue_item_id,
            ", turn given back" if turn_moved else "",
        )
    return turn_moved


def _deactivate(session_id: str) -> None:
    """Deactivate the session and its devices. Blocking."""
    with get_db_session() as db:
        deactivate_session(db, session_id)


def cleanup_session_performance_state(session_id: str):
    """Clean up performance state for a specific session when it ends."""
    if session_id in session_performance_states:
        del session_performance_states[session_id]
        logger.debug("🧹 Cleaned up performance state for session %s", session_id)

    sessions_without_stage.discard(session_id)
    clear_stage(session_id)

    # Also clean up the lock
    if session_id in session_cleanup_locks:
        del session_cleanup_locks[session_id]
        logger.debug("🔓 Cleaned up lock for session %s", session_id)


class AuthenticatedConnection(NamedTuple):
    """Who a socket proved itself to be in its opening `authenticate` message."""

    # The session member id minted at join - the same one REST sends as X-Device-ID.
    # None for a remote control, which isn't one of the session's devices.
    device_id: Optional[str]
    is_session_owner: bool
    is_remote: bool = False


def _is_member(session_id: str, device_id: str) -> bool:
    """Whether the device is a live member of the session. Blocking."""
    with get_db_session() as db:
        return find_session_member(db, session_id, device_id) is not None


def _is_live(session_id: str) -> bool:
    """Whether the session is running. Blocking."""
    with get_db_session() as db:
        return (
            db.query(KaraokeSession.session_id)
            .filter(
                KaraokeSession.session_id == session_id,
                KaraokeSession.is_active.is_(True),
                KaraokeSession.expires_at > utc_now(),
            )
            .first()
            is not None
        )


async def _authenticate_remote(
    token: Optional[str], session_id: str
) -> Optional[AuthenticatedConnection]:
    """A remote control gets in on the host's JWT alone, for their own running session."""
    if not token:
        return None
    is_session_owner, _error = await asyncio.to_thread(
        resolve_host_claim, token, session_id
    )
    if not is_session_owner or not await asyncio.to_thread(_is_live, session_id):
        return None
    return AuthenticatedConnection(None, True, is_remote=True)


async def _authenticate_connection(
    websocket: WebSocket, session_id: str
) -> Optional[AuthenticatedConnection]:
    """
    Read the connection's opening `authenticate` message and check it.

    The message must carry the `device_id` minted by join-by-code or session creation (the
    same credential REST calls send as X-Device-ID). It may also carry the host's JWT.
    With `remote: true` it carries only the JWT (see _authenticate_remote).

    Returns None when the connection is not a member of this live session - a wrong code
    and a wrong device get the same answer, so the socket can't be used to find live codes.
    Otherwise returns the member's device id and whether the connection is the session
    owner. A bad token on a valid device is reported but not fatal: the connection
    continues as a non-owner.
    """
    try:
        raw = await asyncio.wait_for(
            websocket.receive_text(), timeout=AUTH_TIMEOUT_SECONDS
        )
        message = SessionAuthenticateMessage.model_validate_json(raw)
    except (asyncio.TimeoutError, ValidationError):
        return None

    if message.remote:
        return await _authenticate_remote(message.token, session_id)

    device_id = message.device_id
    if not device_id:
        return None

    if not await asyncio.to_thread(_is_member, session_id, device_id):
        return None

    token = message.token
    if not token:
        return AuthenticatedConnection(device_id, False)

    is_session_owner, error = await asyncio.to_thread(
        resolve_host_claim, token, session_id
    )
    if error:
        logger.warning("Session %s host claim failed: %s", session_id, error)
        await websocket.send_text(AuthFailedMessage(reason=error).model_dump_json())
        return AuthenticatedConnection(device_id, False)
    return AuthenticatedConnection(device_id, is_session_owner)


async def _apply_player_message(session_id: str, message: Any) -> bool:
    """Apply a player message from the session owner to the live state and the saved one.

    Returns whether the turn moved.
    """
    state = get_session_performance_state(session_id)
    saved_only: Dict[str, Any] = {}

    if isinstance(message, UpdatePlayerStateMessage):
        changes = {
            name: value
            for name, value in (
                ("is_playing", message.isPlaying),
                ("current_time", message.currentTime),
                ("duration", message.duration),
            )
            if value is not None
        }
    elif isinstance(message, SongProgressMessage):
        changes = {
            "current_time": message.currentTime or 0,
            "is_playing": bool(message.isPlaying),
            "is_ready": (
                message.type == "song_ready"
                if message.isReady is None
                else message.isReady
            ),
        }
        if message.songId:
            changes["current_song_id"] = message.songId
        if message.duration and message.duration > 0:
            changes["duration"] = message.duration
        else:
            saved_only["duration"] = 0
    elif message.type == "song_failed":
        state.is_playing = False
        state.is_ready = False
        return await asyncio.to_thread(record_song_failed, session_id)
    elif message.type == "reset_player_state":
        changes = {"current_time": 0, "is_playing": False}
    else:
        changes = {"is_playing": message.type == "playback_play"}

    for name, value in changes.items():
        setattr(state, name, value)
    return await asyncio.to_thread(
        persist_session_playback_state, session_id, **changes, **saved_only
    )


def _read_message(raw: str) -> Tuple[Any, Optional[str]]:
    """Parse a client's message.

    Returns (message, None), (None, why it was refused), or (None, None) for one to
    ignore: not a JSON object, or a type this server doesn't know (a newer or older page).
    """
    try:
        return SessionClientMessage.model_validate_json(raw).root, None
    except ValidationError as error:
        if error.errors()[0]["type"] in (
            "json_invalid",
            "union_tag_invalid",
            "union_tag_not_found",
        ):
            logger.debug("Ignored a session message: %s", error)
            return None, None

    message = json.loads(raw)
    if not isinstance(message, dict):
        return None, None
    message_type = message["type"]
    if message_type == "presence":
        return None, "Malformed presence report"
    if message_type == "update_performance_control":
        return None, f"Not a performance control: {message.get('control')}"
    if message_type == "open_lyrics_options":
        return None, f"Not a lyrics options mode: {message.get('mode')}"
    return None, f"Malformed {message_type}"


async def websocket_unified_session_endpoint(
    websocket: WebSocket,
    session_id: str,
    manager: SessionConnectionManager,
):
    """
    Unified session WebSocket endpoint.
    Handles all session-related communication: performance controls, player state, and queue management.

    Only session members get in. The first message must be `authenticate` with the
    device's `device_id` (and, for the host, a JWT) - see _authenticate_connection. Until
    it passes, the socket is not in the room and receives nothing.
    """
    await websocket.accept()

    try:
        connection = await _authenticate_connection(websocket, session_id)
    except WebSocketDisconnect:
        return

    if connection is None:
        await websocket.send_text(
            AuthFailedMessage(reason="not_a_member").model_dump_json()
        )
        await websocket.close(code=1008, reason="Not a member of this session")
        return

    is_session_owner = connection.is_session_owner
    member_device_id = connection.device_id

    # Generate ephemeral WebSocket connection ID
    ws_connection_id = f"device_{secrets.token_urlsafe(8)}"
    manager.register(websocket, ws_connection_id)

    # Add device to session (in-memory for WebSocket management)
    manager.join_session(session_id, ws_connection_id, "unified")

    # Join unified session room (covers both performance and queue)
    session_room = manager.get_session_room_name(session_id)
    await manager.join_room(websocket, session_room)

    logger.info(
        "Session %s unified client connected: %s (is_session_owner: %s)",
        session_id,
        ws_connection_id,
        is_session_owner,
    )

    if connection.is_remote:
        session_remote_connections.setdefault(session_id, set()).add(ws_connection_id)
    elif is_session_owner:
        _register_owner_connection(session_id, ws_connection_id)
        sessions_without_stage.discard(session_id)

    # Host reconnecting within the grace period - cancel pending termination
    if is_session_owner and session_id in session_termination_tasks:
        session_termination_tasks.pop(session_id).cancel()
        logger.info(
            f"🔄 Host reconnected to session {session_id} - cancelling pending termination"
        )

    # An error out of the loop counts as a dropped connection.
    close_code = 1006
    try:
        # Hydrate in-memory state from persisted playback state before greeting client
        persisted = await asyncio.to_thread(load_persisted_playback_state, session_id)
        hydrate_session_performance_state(session_id, persisted)
        presence = await build_performer_presence(manager, session_id)

        # Send current state to new connection
        await websocket.send_text(
            SessionConnectedMessage(
                session_id=session_id,
                device_id=ws_connection_id,
                is_session_owner=is_session_owner,
                performance_state=get_session_performance_state(session_id),
                # So a stage that connects mid-song knows whose phone is open
                # without waiting for someone's phone to change.
                presence=presence,
            ).model_dump_json()
        )

        async def refuse(action: str, reason: str) -> None:
            await websocket.send_text(
                PermissionDeniedMessage(action=action, reason=reason).model_dump_json()
            )

        while True:
            raw = await websocket.receive_text()
            message, refusal = _read_message(raw)
            if message is None:
                if refusal is not None:
                    await refuse(json.loads(raw)["type"], refusal)
                continue

            if message.type in HOST_ONLY_MESSAGES and not is_session_owner:
                await refuse(message.type, "Host-only action")
                continue

            if message.type in STAGE_REPORTS and is_waiting_for_stage(
                session_id, websocket
            ):
                continue

            # === PRESENCE ===
            # Sent by every device on open, on each visibility change and on each
            # route change. Recorded against the device this socket authenticated
            # as - a socket can only ever speak for itself.
            if isinstance(message, PresenceMessage):
                if member_device_id is None:
                    continue  # A remote control is nobody's phone.

                changed = manager.set_presence(
                    session_id,
                    member_device_id,
                    ws_connection_id,
                    message.visible,
                    message.on_controls,
                )

                # Personal reply: which roster seat this device is. The phone
                # compares it with the queue's current item to know its song has
                # started. Looked up per report, so a seat linked after connect
                # is picked up on the next one.
                performer_id = await asyncio.to_thread(
                    find_linked_performer_id, session_id, member_device_id
                )
                await websocket.send_text(
                    PresenceAcknowledgedMessage(
                        performer_id=performer_id
                    ).model_dump_json()
                )

                if changed:
                    await broadcast_presence_update(manager, session_id)

            # === WHICH TAB IS THE STAGE ===
            elif isinstance(message, ClaimStageMessage):
                await claim_stage(session_id, websocket, message)

            elif message.type == "release_stage":
                await leave_stage(session_id, websocket)

            # === PERFORMANCE CONTROLS ===
            elif message.type == "join_performance":
                await websocket.send_text(
                    PlayerStateMessage(
                        type="performance_state",
                        state=get_session_performance_state(session_id),
                    ).model_dump_json()
                )

            elif isinstance(message, UpdatePerformanceControlMessage):
                control = message.control
                # Checked before it's stored: everyone in the session is sent
                # the whole state, so one bad value would reach them all.
                try:
                    controls = PerformanceControls.model_validate(
                        {control: message.value}
                    )
                except ValidationError:
                    await refuse(message.type, f"Not a valid value for {control}")
                    continue

                value = getattr(controls, control)
                setattr(get_session_performance_state(session_id), control, value)

                # Broadcast to all devices in this session
                await manager.broadcast_to_room(
                    session_room,
                    ControlUpdatedMessage(control=control, value=value),
                    exclude=websocket,
                )

            # === PLAYER STATE ===
            # Start the song over. The stage does it and reports back, so there's
            # nothing to store here.
            elif message.type == "playback_restart":
                await manager.broadcast_to_room(
                    session_room, PlaybackRestartMessage(), exclude=websocket
                )

            elif message.type in HOST_ONLY_MESSAGES:
                turn_moved = await _apply_player_message(session_id, message)

                # Broadcast to all devices in this session
                await manager.broadcast_to_room(
                    session_room,
                    PlayerStateMessage(
                        type=(
                            "performance_state"
                            if message.type == "update_player_state"
                            else message.type
                        ),
                        state=get_session_performance_state(session_id),
                    ),
                    exclude=websocket,
                )
                if turn_moved:
                    await broadcast_queue_update(manager, session_id)

            # === LYRICS OPTIONS PANEL ===
            # Any member (the singer's phone, the host) can open the panel on
            # the TV, for whoever has the mouse there. Nothing is stored: it's
            # a nudge, not session state.
            elif isinstance(message, OpenLyricsOptionsMessage):
                await manager.broadcast_to_room(
                    session_room,
                    LyricsOptionsOpenedMessage(mode=message.mode),
                    exclude=websocket,
                )

            elif message.type == "close_lyrics_options":
                await manager.broadcast_to_room(
                    session_room, LyricsOptionsClosedMessage(), exclude=websocket
                )

            # === QUEUE MANAGEMENT MESSAGES ===
            elif message.type == "join_queue_room":
                await websocket.send_text(
                    QueueJoinedMessage(room=session_room).model_dump_json()
                )

            elif message.type == "request_queue_update":
                payload = await asyncio.to_thread(load_queue_payload, session_id)
                if payload is not None:
                    await websocket.send_text(payload.model_dump_json())

    except WebSocketDisconnect as closed:
        close_code = closed.code
        logger.info(
            f"Session {session_id} unified client disconnected: {ws_connection_id} (is_session_owner: {is_session_owner})"
        )

        manager.disconnect(websocket)
        manager.leave_session(ws_connection_id, session_id)

        # If the host's last open device disconnected, start a grace period before
        # terminating the session. This allows the host to survive a page refresh or
        # brief network interruption without destroying the session for all connected
        # performers. Closing one of several host devices leaves the session alone, and
        # so does closing a remote control while the stage is there.
        if connection.is_remote:
            _release_remote_connection(session_id, ws_connection_id)
        elif is_session_owner and _release_owner_connection(
            session_id, ws_connection_id
        ):
            sessions_without_stage.add(session_id)

        if is_session_owner and _nobody_runs_the_session(session_id):

            async def terminate_session_after_grace():
                try:
                    await asyncio.sleep(HOST_DISCONNECT_GRACE_SECONDS)

                    # Use lock to prevent race conditions during cleanup
                    cleanup_lock = get_session_cleanup_lock(session_id)
                    async with cleanup_lock:
                        logger.warning(
                            f"🛑 Host grace period expired for session {session_id} - terminating session"
                        )

                        # Deactivate rather than delete: the queue, playback state and
                        # roster have to survive a host whose phone simply locked.
                        try:
                            await asyncio.to_thread(_deactivate, session_id)
                        except Exception as e:
                            logger.error(
                                "❌ Failed to deactivate session %s: %s", session_id, e
                            )

                        # Broadcasts session_ended, closes every socket in the room and
                        # clears this session's performance state.
                        await manager.force_close_session_connections(
                            session_id, reason="Host disconnected"
                        )

                        # Remove the termination task entry
                        session_termination_tasks.pop(session_id, None)

                except asyncio.CancelledError:
                    logger.info(
                        f"✅ Host reconnected within grace period - session {session_id} preserved"
                    )
                    session_termination_tasks.pop(session_id, None)

            logger.warning(
                f"⏳ Host disconnected from session {session_id} - "
                f"waiting {HOST_DISCONNECT_GRACE_SECONDS}s for reconnect before terminating"
            )
            task = asyncio.create_task(terminate_session_after_grace())
            session_termination_tasks[session_id] = task

    finally:
        if connection.is_remote:
            _release_remote_connection(session_id, ws_connection_id)
        elif is_session_owner:
            _release_owner_connection(session_id, ws_connection_id)
            # Shielded for the same reason as presence below.
            await asyncio.shield(leave_stage(session_id, websocket, close_code))

        # However the socket ended - a clean close or an error out of the loop -
        # it is no longer anyone's open page. A stale "on screen" would hide the
        # stage's prompt for exactly the phone that needs it.
        # Shielded: the roster read runs in a thread, and a handler cancelled
        # while it waits (server shutdown, the test client) would otherwise
        # never tell the room this phone is gone.
        if manager.drop_presence(session_id, ws_connection_id):
            await asyncio.shield(broadcast_presence_update(manager, session_id))

"""
Which browser tab is the stage.

Any browser signed in as the host can open `/stage`, but only one tab plays the
songs. The first one to ask holds the stage. Later ones wait, silent, until
someone moves the stage to them or the holder is gone.

A tab is known by the `stage_id` it made up, not by its device id: two tabs of
one browser are the same device. A tab keeps its `stage_id` across a reload, so
a holder that comes back is still the stage.

In memory only: it describes live sockets. After a server restart every tab
says which role it had, so the running stage gets its place back.
"""

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Dict, Literal, Optional

from fastapi import WebSocket

from app.schemas.ws import ClaimStageMessage, StageRoleMessage

logger = logging.getLogger(__name__)

# How long the stage is kept for a holder whose page closed: long enough for a
# reload on a slow TV.
STAGE_RELOAD_GRACE_SECONDS = 10

# How long it's kept for one that dropped off the network. Its song plays on
# from memory meanwhile, so handing the stage over early would mean two players.
STAGE_DROPPED_GRACE_SECONDS = 30

# The close codes of a socket the browser closed itself: a deliberate close, a page
# going away, a close without a reason. A dropped connection is 1006.
_CLEAN_CLOSE_CODES = frozenset({1000, 1001, 1005})


@dataclass
class _Stage:
    # The tab that is the stage. None when only waiting tabs are known, right
    # after a server restart.
    stage_id: Optional[str] = None
    # Its socket. None while it is away and its place is being kept.
    holder: Optional[WebSocket] = None
    # The other open stage tabs, oldest first.
    waiting: Dict[WebSocket, str] = field(default_factory=dict)
    # Hands the stage on when the holder doesn't come back.
    handover: Optional[asyncio.Task] = None


_stages: Dict[str, _Stage] = {}


async def _tell(
    websocket: WebSocket, role: Literal["active", "standby"], stage: _Stage
) -> None:
    message = StageRoleMessage(role=role, stage_connected=stage.holder is not None)
    try:
        await websocket.send_text(message.model_dump_json())
    except Exception as error:  # Closed under us: its own handler cleans up.
        logger.debug("Couldn't tell a stage tab its role: %s", error)


async def _tell_waiting(stage: _Stage) -> None:
    for websocket in list(stage.waiting):
        await _tell(websocket, "standby", stage)


def _cancel_handover(stage: _Stage) -> None:
    if stage.handover is not None:
        stage.handover.cancel()
        stage.handover = None


def _hold(stage: _Stage, websocket: WebSocket, stage_id: str) -> None:
    _cancel_handover(stage)
    stage.waiting.pop(websocket, None)
    stage.stage_id = stage_id
    stage.holder = websocket


def _keep_place(session_id: str, stage: _Stage, seconds: float) -> None:
    """Hand the stage on after `seconds`, unless the holder is back by then."""

    async def hand_over() -> None:
        await asyncio.sleep(seconds)
        stage.handover = None
        await _pass_on(session_id, stage)

    _cancel_handover(stage)
    stage.handover = asyncio.create_task(hand_over())


async def _pass_on(session_id: str, stage: _Stage) -> None:
    """The holder is gone: the tab opened last becomes the stage."""
    if not stage.waiting:
        if _stages.get(session_id) is stage:
            del _stages[session_id]
        return
    websocket, stage_id = list(stage.waiting.items())[-1]
    _hold(stage, websocket, stage_id)
    logger.info("Session %s: the stage passed to a waiting tab", session_id)
    await _tell(websocket, "active", stage)
    await _tell_waiting(stage)


async def claim_stage(
    session_id: str, websocket: WebSocket, message: ClaimStageMessage
) -> None:
    """A tab opened `/stage`, came back, or asked to have the stage moved to it."""
    stage = _stages.get(session_id)
    if stage is None:
        stage = _stages[session_id] = _Stage()
        if message.last_role == "standby" and not message.take:
            # The server restarted and a waiting tab got here before the stage did.
            _keep_place(session_id, stage, STAGE_DROPPED_GRACE_SECONDS)

    is_holder = stage.stage_id == message.stage_id
    # Nobody has it, and nobody's place is being kept unless it's this tab's.
    is_free = stage.stage_id is None and (
        stage.handover is None or message.last_role == "active"
    )
    if not (is_holder or is_free or message.take):
        stage.waiting[websocket] = message.stage_id
        logger.info("Session %s: another tab has the stage; this one waits", session_id)
        await _tell(websocket, "standby", stage)
        return

    previous, previous_id = stage.holder, stage.stage_id
    _hold(stage, websocket, message.stage_id)
    # The same tab on an older socket is just a reconnect.
    if previous is not None and previous_id is not None and not is_holder:
        stage.waiting[previous] = previous_id
        logger.info("Session %s: the stage moved to another tab", session_id)
    # The old stage hears first, so it is quiet before the new one starts.
    await _tell_waiting(stage)
    await _tell(websocket, "active", stage)


async def leave_stage(
    session_id: str, websocket: WebSocket, close_code: Optional[int] = None
) -> None:
    """A stage tab left. Without a `close_code` it gave the stage up on purpose."""
    stage = _stages.get(session_id)
    if stage is None:
        return
    if stage.waiting.pop(websocket, None) is not None:
        if stage.stage_id is None and not stage.waiting:
            clear_stage(session_id)
        return
    if stage.holder is not websocket:
        return

    stage.holder = None
    if close_code is None:
        await _pass_on(session_id, stage)
        return
    _keep_place(
        session_id,
        stage,
        (
            STAGE_RELOAD_GRACE_SECONDS
            if close_code in _CLEAN_CLOSE_CODES
            else STAGE_DROPPED_GRACE_SECONDS
        ),
    )
    await _tell_waiting(stage)


def is_waiting_for_stage(session_id: str, websocket: WebSocket) -> bool:
    """This tab opened the stage, but another one is it."""
    stage = _stages.get(session_id)
    return stage is not None and websocket in stage.waiting


def clear_stage(session_id: str) -> None:
    """The session ended."""
    stage = _stages.pop(session_id, None)
    if stage is not None:
        _cancel_handover(stage)

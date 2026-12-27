"""
WebSocket Jobs endpoint for Open Karaoke Studio

Handles real-time job updates and status broadcasting.
Replaces Flask-SocketIO with native FastAPI WebSocket support.
"""

import asyncio
import json
import logging
from typing import List

from fastapi import WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from app.db.database import get_db_session
from app.db.models import User
from app.schemas.job import JobData
from app.schemas.ws import (
    AuthFailedMessage,
    JobMessage,
    JobsAuthenticateMessage,
    JobsConnectedMessage,
    JobsErrorMessage,
    JobsListMessage,
    JobsSubscribedMessage,
    JobsUnsubscribedMessage,
)
from app.services.auth_service import verify_token
from app.services.jobs_service import JobsService
from app.services.session_service import find_session_member

from .connection_manager import SessionConnectionManager

logger = logging.getLogger(__name__)

AUTH_TIMEOUT_SECONDS = 10


def _credentials_valid(message: JobsAuthenticateMessage) -> bool:
    """Whether an `authenticate` message proves an account or a session membership.

    The same two credentials REST accepts (require_host_or_session_member): any
    valid account token, or a session id + the device id minted when that device
    joined a live session.
    """
    with get_db_session() as db:
        if message.token:
            payload = verify_token(message.token)
            user_id = payload.get("sub") if payload else None
            if user_id is not None and db.get(User, int(user_id)) is not None:
                return True

        if message.session_id and message.device_id:
            member = find_session_member(db, message.session_id, message.device_id)
            return member is not None

    return False


async def _authenticate_connection(websocket: WebSocket) -> bool:
    """Read the opening `authenticate` message and check its credentials."""
    try:
        raw = await asyncio.wait_for(
            websocket.receive_text(), timeout=AUTH_TIMEOUT_SECONDS
        )
        message = JobsAuthenticateMessage.model_validate_json(raw)
    except (asyncio.TimeoutError, ValidationError):
        return False

    return await asyncio.to_thread(_credentials_valid, message)


async def get_current_jobs_list() -> List[JobData]:
    """Get currently in-flight song jobs (pending, downloading, processing).

    Only jobs tied to a song go out. Other job rows (a session's playlist export)
    carry the session's join code in their id and title, and every session's
    members share this feed.
    """
    try:
        jobs_service = JobsService()
        jobs = await asyncio.to_thread(jobs_service.get_in_flight_jobs)
        return [JobData(**job.to_dict()) for job in jobs if job.song_id]
    except Exception as e:
        logger.error("Error getting in-flight jobs list: %s", e)
        return []


async def websocket_jobs_endpoint(
    websocket: WebSocket, manager: SessionConnectionManager
):
    """
    WebSocket endpoint for real-time job updates.

    The first message must be `authenticate`, carrying an account `token` or a
    session member's `session_id` + `device_id`. Until it passes, the socket is
    not in the room and receives nothing; a failure gets `auth_failed` and a
    1008 close.
    """
    await websocket.accept()

    try:
        authenticated = await _authenticate_connection(websocket)
    except WebSocketDisconnect:
        return

    if not authenticated:
        await websocket.send_text(
            AuthFailedMessage(reason="not_authenticated").model_dump_json()
        )
        await websocket.close(code=1008, reason="Login or session membership required")
        return

    manager.register(websocket)
    jobs_room = "jobs_updates"
    await manager.join_room(websocket, jobs_room)

    logger.debug("Jobs client connected: %d", id(websocket))

    try:
        # Send connection confirmation
        await websocket.send_text(JobsConnectedMessage().model_dump_json())

        while True:
            data = await websocket.receive_text()
            message = json.loads(data)
            message_type = message.get("type")

            if message_type == "subscribe_to_jobs":
                # Client explicitly subscribed to job updates
                await websocket.send_text(JobsSubscribedMessage().model_dump_json())

                # Send current jobs list to the newly subscribed client
                await websocket.send_text(
                    JobsListMessage(
                        jobs=await get_current_jobs_list()
                    ).model_dump_json()
                )

                logger.debug("Client %d subscribed to job updates", id(websocket))

            elif message_type == "unsubscribe_from_jobs":
                # Client unsubscribed from job updates
                await manager.leave_room(websocket, jobs_room)
                await websocket.send_text(JobsUnsubscribedMessage().model_dump_json())

                logger.debug("Client %d unsubscribed from job updates", id(websocket))

            elif message_type == "request_jobs_list":
                # Send current jobs list on demand
                await websocket.send_text(
                    JobsListMessage(
                        jobs=await get_current_jobs_list()
                    ).model_dump_json()
                )

            else:
                await websocket.send_text(
                    JobsErrorMessage(
                        message=f"Unknown message type: {message_type}"
                    ).model_dump_json()
                )

    except WebSocketDisconnect:
        manager.disconnect(websocket)
        logger.debug("Jobs client disconnected: %d", id(websocket))


# Job broadcasting functions for Celery integration
async def broadcast_job_update(manager: SessionConnectionManager, job: JobData):
    """Broadcast job update to all subscribed clients."""
    await manager.broadcast_to_room(
        "jobs_updates", JobMessage(type="job_updated", job=job)
    )


async def broadcast_job_created(manager: SessionConnectionManager, job: JobData):
    """Broadcast new job creation to all subscribed clients."""
    await manager.broadcast_to_room(
        "jobs_updates", JobMessage(type="job_created", job=job)
    )


async def broadcast_job_completed(manager: SessionConnectionManager, job: JobData):
    """Broadcast job completion to all subscribed clients."""
    await manager.broadcast_to_room(
        "jobs_updates", JobMessage(type="job_completed", job=job)
    )


async def broadcast_job_failed(manager: SessionConnectionManager, job: JobData):
    """Broadcast job failure to all subscribed clients.

    NOTE: this has no production callers. Job failures happen inside the
    Celery worker process, which cannot reach this API-process-only
    `manager`. Failure state instead reaches clients via the periodic
    in-flight jobs list (see `get_current_jobs_list`) dropping the job and
    the frontend's `useJobsWebSocket` invalidating the song query.
    """
    await manager.broadcast_to_room(
        "jobs_updates", JobMessage(type="job_failed", job=job)
    )


async def broadcast_job_cancelled(manager: SessionConnectionManager, job: JobData):
    """Broadcast job cancellation to all subscribed clients."""
    await manager.broadcast_to_room(
        "jobs_updates", JobMessage(type="job_cancelled", job=job)
    )

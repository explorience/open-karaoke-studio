# backend/tests/integration/test_ws_host_authority.py
"""
Regression tests for WebSocket host authority.

Guards the bug where `device_id` was declared on the inner handler but never forwarded by
the registered route, so `is_session_owner` was False for every connection ever made (774/774 in
production logs). Host authority now derives from the authenticated user via the
`authenticate` message, so these tests assert that contract directly.

They also guard membership: the opening `authenticate` must carry the device id of an active
member of the session, and a wrong code is indistinguishable from a wrong device.
"""

import time
import uuid
from datetime import timedelta
from typing import Optional

import pytest
from fastapi import WebSocketDisconnect
from fastapi.testclient import TestClient
from tests.conftest import create_test_app

import app.db.models as models
from app.db.database import SessionLocal
from app.services.auth_service import create_access_token
from app.utils.clock import utc_now


@pytest.fixture(scope="function")
def ws_setup():
    """App with factories that seed the shared test database."""
    app = create_test_app()
    setup_session = SessionLocal()

    def user_factory(username: str) -> models.User:
        user = models.User(username=username, is_host=True, is_admin=False)
        user.set_password("irrelevant-for-these-tests")
        setup_session.add(user)
        setup_session.commit()
        setup_session.refresh(user)
        return user

    def session_factory(
        host_user_id, session_id: Optional[str] = None
    ) -> models.KaraokeSession:
        session_id = session_id or str(uuid.uuid4())[:4].upper()
        session = models.KaraokeSession(
            session_id=session_id,
            display_code=session_id,
            host_device_id=f"rest_{uuid.uuid4().hex[:12]}",
            host_user_id=host_user_id,
            is_active=True,
            expires_at=utc_now() + timedelta(hours=1),
        )
        setup_session.add(session)
        setup_session.commit()
        setup_session.refresh(session)
        return session

    def device_factory(session_id: str, is_active: bool = True) -> str:
        device = models.SessionDevice(
            session_id=session_id,
            device_id=f"rest_{uuid.uuid4().hex[:12]}",
            device_type="performer",
            is_active=is_active,
        )
        setup_session.add(device)
        setup_session.commit()
        return device.device_id

    try:
        with TestClient(app) as client:
            yield client, user_factory, session_factory, device_factory
    finally:
        setup_session.close()


def _greeting(websocket):
    """Read messages until the session_connected greeting; return (greeting, seen before)."""
    seen = []
    for _ in range(5):
        message = websocket.receive_json()
        if message.get("type") == "session_connected":
            return message, seen
        seen.append(message)
    raise AssertionError("never received session_connected")


def _assert_rejected(client, session_id, device_id):
    """The server answers not_a_member and closes with 1008."""
    with client.websocket_connect(f"/ws/session/{session_id}") as websocket:
        websocket.send_json({"type": "authenticate", "device_id": device_id})
        assert websocket.receive_json() == {
            "type": "auth_failed",
            "reason": "not_a_member",
        }
        with pytest.raises(WebSocketDisconnect) as closed:
            websocket.receive_json()
    assert closed.value.code == 1008


def _collect_until(websocket, sentinel_type, max_messages=8):
    """
    Read until `sentinel_type` arrives and return every message seen.

    Host-only actions are silent on success, so tests follow them with a message that
    always replies. Reading blocks forever otherwise.
    """
    seen = []
    for _ in range(max_messages):
        message = websocket.receive_json()
        seen.append(message)
        if message.get("type") == sentinel_type:
            return seen
    raise AssertionError(
        f"never received {sentinel_type}; saw {[m.get('type') for m in seen]}"
    )


def test_member_device_connects_unprivileged(ws_setup):
    """A member device without a token gets in, with no host authority."""
    client, user_factory, session_factory, device_factory = ws_setup
    host = user_factory("host")
    session = session_factory(host_user_id=host.id)
    device_id = device_factory(session.session_id)

    with client.websocket_connect(f"/ws/session/{session.session_id}") as websocket:
        websocket.send_json({"type": "authenticate", "device_id": device_id})
        greeting, _ = _greeting(websocket)

    assert greeting["is_session_owner"] is False


def test_unknown_device_is_rejected(ws_setup):
    client, user_factory, session_factory, _device_factory = ws_setup
    session = session_factory(host_user_id=user_factory("host").id)

    _assert_rejected(client, session.session_id, "rest_notarealone")


def test_unknown_code_looks_the_same_as_unknown_device(ws_setup):
    """A wrong code gets the exact same answer, so the socket can't confirm live codes."""
    client, *_ = ws_setup

    _assert_rejected(client, "ZZZZ", "rest_notarealone")


def test_device_from_another_session_is_rejected(ws_setup):
    client, user_factory, session_factory, device_factory = ws_setup
    host = user_factory("host")
    session = session_factory(host_user_id=host.id)
    other = session_factory(host_user_id=host.id)

    _assert_rejected(client, session.session_id, device_factory(other.session_id))


def test_device_that_left_is_rejected(ws_setup):
    client, user_factory, session_factory, device_factory = ws_setup
    session = session_factory(host_user_id=user_factory("host").id)

    _assert_rejected(
        client,
        session.session_id,
        device_factory(session.session_id, is_active=False),
    )


def test_missing_device_id_is_rejected(ws_setup):
    """A token alone is not membership - the host's devices carry device ids too."""
    client, user_factory, session_factory, _device_factory = ws_setup
    host = user_factory("host")
    session = session_factory(host_user_id=host.id)

    with client.websocket_connect(f"/ws/session/{session.session_id}") as websocket:
        websocket.send_json(
            {"type": "authenticate", "token": create_access_token(host)}
        )
        assert websocket.receive_json()["reason"] == "not_a_member"


def test_first_message_must_be_authenticate(ws_setup):
    """Anything sent before authenticating gets the connection dropped, not answered."""
    client, user_factory, session_factory, _device_factory = ws_setup
    session = session_factory(host_user_id=user_factory("host").id)

    with client.websocket_connect(f"/ws/session/{session.session_id}") as websocket:
        websocket.send_json({"type": "request_queue_update"})
        assert websocket.receive_json()["reason"] == "not_a_member"


def test_host_token_grants_host_authority(ws_setup):
    """The session owner's JWT elevates the connection. This is the 774/774 regression."""
    client, user_factory, session_factory, device_factory = ws_setup
    host = user_factory("host")
    session = session_factory(host_user_id=host.id)

    with client.websocket_connect(f"/ws/session/{session.session_id}") as websocket:
        websocket.send_json(
            {
                "type": "authenticate",
                "device_id": device_factory(session.session_id),
                "token": create_access_token(host),
            }
        )
        greeting, before = _greeting(websocket)

    assert greeting["is_session_owner"] is True
    assert before == []


def test_non_owner_token_does_not_grant_host_authority(ws_setup):
    """A valid token for someone who does not own the session confers nothing."""
    client, user_factory, session_factory, device_factory = ws_setup
    host = user_factory("host")
    stranger = user_factory("stranger")
    session = session_factory(host_user_id=host.id)

    with client.websocket_connect(f"/ws/session/{session.session_id}") as websocket:
        websocket.send_json(
            {
                "type": "authenticate",
                "device_id": device_factory(session.session_id),
                "token": create_access_token(stranger),
            }
        )
        greeting, before = _greeting(websocket)

    assert greeting["is_session_owner"] is False
    assert before == []


def test_garbage_token_is_reported_but_membership_stands(ws_setup):
    """A bad token is reported, and the member device still gets in as a non-owner."""
    client, user_factory, session_factory, device_factory = ws_setup
    session = session_factory(host_user_id=user_factory("host").id)

    with client.websocket_connect(f"/ws/session/{session.session_id}") as websocket:
        websocket.send_json(
            {
                "type": "authenticate",
                "device_id": device_factory(session.session_id),
                "token": "not-a-jwt",
            }
        )
        greeting, before = _greeting(websocket)

    assert before == [{"type": "auth_failed", "reason": "invalid_token"}]
    assert greeting["is_session_owner"] is False


def test_session_without_owner_has_no_host(ws_setup):
    """A session with a null host_user_id cannot grant host authority to anyone."""
    client, user_factory, session_factory, device_factory = ws_setup
    host = user_factory("host")
    session = session_factory(host_user_id=None)

    with client.websocket_connect(f"/ws/session/{session.session_id}") as websocket:
        websocket.send_json(
            {
                "type": "authenticate",
                "device_id": device_factory(session.session_id),
                "token": create_access_token(host),
            }
        )
        greeting, before = _greeting(websocket)

    assert before == [{"type": "auth_failed", "reason": "session_has_no_host"}]
    assert greeting["is_session_owner"] is False


def test_host_only_action_rejected_for_non_owner(ws_setup):
    """Playback control is refused for a member that hasn't proven it owns the session."""
    client, user_factory, session_factory, device_factory = ws_setup
    session = session_factory(host_user_id=user_factory("host").id)

    with client.websocket_connect(f"/ws/session/{session.session_id}") as websocket:
        websocket.send_json(
            {"type": "authenticate", "device_id": device_factory(session.session_id)}
        )
        _greeting(websocket)
        websocket.send_json({"type": "playback_play"})
        # join_performance always replies, giving the read loop a terminating sentinel
        websocket.send_json({"type": "join_performance"})
        seen = _collect_until(websocket, "performance_state")

    denied = [m for m in seen if m.get("type") == "permission_denied"]
    assert denied, "expected permission_denied for a non-owner"
    assert denied[0]["action"] == "playback_play"


def test_host_only_action_allowed_for_owner(ws_setup):
    """With the owner's token, the same action is accepted rather than denied."""
    client, user_factory, session_factory, device_factory = ws_setup
    host = user_factory("host")
    session = session_factory(host_user_id=host.id)

    with client.websocket_connect(f"/ws/session/{session.session_id}") as websocket:
        websocket.send_json(
            {
                "type": "authenticate",
                "device_id": device_factory(session.session_id),
                "token": create_access_token(host),
            }
        )
        assert _greeting(websocket)[0]["is_session_owner"] is True

        websocket.send_json({"type": "playback_play"})
        websocket.send_json({"type": "join_performance"})
        seen = _collect_until(websocket, "performance_state")

    assert not any(
        m.get("type") == "permission_denied" for m in seen
    ), "authenticated host must not be refused playback control"


def _connect_owner(client, session_id, device_id, token):
    websocket = client.websocket_connect(f"/ws/session/{session_id}")
    ws = websocket.__enter__()
    ws.send_json({"type": "authenticate", "device_id": device_id, "token": token})
    assert _greeting(ws)[0]["is_session_owner"] is True
    return websocket, ws


def _session_is_active(session_id: str) -> bool:
    db = SessionLocal()
    try:
        return (
            db.query(models.KaraokeSession.is_active)
            .filter(models.KaraokeSession.session_id == session_id)
            .scalar()
        )
    finally:
        db.close()


GRACE = 0.2


def test_closing_one_of_two_host_devices_keeps_the_session(ws_setup, monkeypatch):
    """The stage stays up when the host closes their phone; only the last device counts."""
    import app.ws.session_specific as session_specific

    monkeypatch.setattr(session_specific, "HOST_DISCONNECT_GRACE_SECONDS", GRACE)
    client, user_factory, session_factory, device_factory = ws_setup
    host = user_factory("host")
    session = session_factory(host_user_id=host.id)
    token = create_access_token(host)

    stage_cm, stage = _connect_owner(
        client, session.session_id, device_factory(session.session_id), token
    )
    try:
        phone_cm, _phone = _connect_owner(
            client, session.session_id, device_factory(session.session_id), token
        )
        phone_cm.__exit__(None, None, None)

        time.sleep(GRACE * 3)

        # The stage is still connected and still answered, not sent session_ended.
        stage.send_json({"type": "join_performance"})
        seen = _collect_until(stage, "performance_state")
        assert not any(m.get("type") == "session_ended" for m in seen)
        assert _session_is_active(session.session_id) is True
    finally:
        stage_cm.__exit__(None, None, None)


def test_closing_the_last_host_device_ends_the_session(ws_setup, monkeypatch):
    import app.ws.session_specific as session_specific

    monkeypatch.setattr(session_specific, "HOST_DISCONNECT_GRACE_SECONDS", GRACE)
    client, user_factory, session_factory, device_factory = ws_setup
    host = user_factory("host")
    session = session_factory(host_user_id=host.id)
    token = create_access_token(host)

    for _ in range(2):
        cm, _ws = _connect_owner(
            client, session.session_id, device_factory(session.session_id), token
        )
        cm.__exit__(None, None, None)

    deadline = time.monotonic() + GRACE * 20
    while _session_is_active(session.session_id) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert _session_is_active(session.session_id) is False


# --- remote controls (the admin Live page) ----------------------------------


def _connect_remote(client, session_id, token):
    websocket = client.websocket_connect(f"/ws/session/{session_id}")
    ws = websocket.__enter__()
    ws.send_json({"type": "authenticate", "remote": True, "token": token})
    greeting, _ = _greeting(ws)
    assert greeting["is_session_owner"] is True
    return websocket, ws


def _wait_until_ended(session_id):
    deadline = time.monotonic() + GRACE * 20
    while _session_is_active(session_id) and time.monotonic() < deadline:
        time.sleep(0.05)
    return not _session_is_active(session_id)


def test_remote_needs_the_hosts_own_running_session(ws_setup):
    client, user_factory, session_factory, _ = ws_setup
    host, other = user_factory("host"), user_factory("other")
    session = session_factory(host_user_id=host.id)

    def rejected(token):
        with client.websocket_connect(f"/ws/session/{session.session_id}") as ws:
            ws.send_json({"type": "authenticate", "remote": True, "token": token})
            return ws.receive_json()["type"] == "auth_failed"

    assert rejected(None)
    assert rejected("garbage")
    assert rejected(create_access_token(other))
    with SessionLocal() as db:
        db.query(models.KaraokeSession).update({"is_active": False})
        db.commit()
    assert rejected(create_access_token(host))


def test_remote_controls_reach_the_stage_and_each_other(ws_setup):
    client, user_factory, session_factory, device_factory = ws_setup
    host = user_factory("host")
    session = session_factory(host_user_id=host.id)
    token = create_access_token(host)
    stage_cm, stage = _connect_owner(
        client, session.session_id, device_factory(session.session_id), token
    )
    a_cm, remote_a = _connect_remote(client, session.session_id, token)
    b_cm, remote_b = _connect_remote(client, session.session_id, token)
    try:
        for message in (
            {"type": "playback_play"},
            {"type": "playback_pause"},
            {"type": "playback_restart"},
        ):
            remote_a.send_json(message)
            assert stage.receive_json()["type"] == message["type"]
            assert remote_b.receive_json()["type"] == message["type"]
        remote_a.send_json(
            {
                "type": "update_performance_control",
                "control": "vocal_volume",
                "value": 0.4,
            }
        )
        assert stage.receive_json()["value"] == 0.4
        assert remote_b.receive_json()["value"] == 0.4
        with SessionLocal() as db:
            assert db.query(models.SessionDevice).count() == 1
    finally:
        for cm in (b_cm, a_cm, stage_cm):
            cm.__exit__(None, None, None)


def test_a_bad_control_value_reaches_nobody(ws_setup):
    """The whole state goes to every device, so one bad value would break them all."""
    client, user_factory, session_factory, device_factory = ws_setup
    host = user_factory("host")
    session = session_factory(host_user_id=host.id)
    token = create_access_token(host)
    stage_cm, stage = _connect_owner(
        client, session.session_id, device_factory(session.session_id), token
    )
    remote_cm, remote = _connect_remote(client, session.session_id, token)
    try:
        for control, value in (("vocal_volume", "loud"), ("lyrics_size", 3)):
            remote.send_json(
                {
                    "type": "update_performance_control",
                    "control": control,
                    "value": value,
                }
            )
            assert remote.receive_json() == {
                "type": "permission_denied",
                "action": "update_performance_control",
                "reason": f"Not a valid value for {control}",
            }
        # Not JSON, not an object, and a type from another version: ignored.
        for raw in ("{", "[]", '{"type": "from_a_newer_page"}'):
            remote.send_text(raw)
        remote.send_json({"type": "join_performance"})
        state = remote.receive_json()["state"]
        assert state["vocal_volume"] == 0
        assert state["lyrics_size"] == "medium"

        remote.send_json({"type": "playback_pause"})
        assert stage.receive_json()["type"] == "playback_pause"
    finally:
        for cm in (remote_cm, stage_cm):
            cm.__exit__(None, None, None)


def test_restart_is_host_only(ws_setup):
    client, _, session_factory, device_factory = ws_setup
    session = session_factory(host_user_id=None)
    with client.websocket_connect(f"/ws/session/{session.session_id}") as ws:
        ws.send_json(
            {
                "type": "authenticate",
                "device_id": device_factory(session.session_id),
            }
        )
        _greeting(ws)
        ws.send_json({"type": "playback_restart"})
        assert ws.receive_json()["type"] == "permission_denied"


def test_closing_a_remote_never_ends_a_session_the_stage_has_not_left(
    ws_setup, monkeypatch
):
    """With the stage open, and before it's back after a server restart."""
    import app.ws.session_specific as session_specific

    monkeypatch.setattr(session_specific, "HOST_DISCONNECT_GRACE_SECONDS", GRACE)
    client, user_factory, session_factory, device_factory = ws_setup
    host = user_factory("host")
    session = session_factory(host_user_id=host.id)
    token = create_access_token(host)

    _connect_remote(client, session.session_id, token)[0].__exit__(None, None, None)
    time.sleep(GRACE * 3)
    assert _session_is_active(session.session_id) is True

    stage_cm, _stage = _connect_owner(
        client, session.session_id, device_factory(session.session_id), token
    )
    _connect_remote(client, session.session_id, token)[0].__exit__(None, None, None)
    time.sleep(GRACE * 3)
    assert _session_is_active(session.session_id) is True
    stage_cm.__exit__(None, None, None)
    assert _wait_until_ended(session.session_id)


def test_an_open_remote_keeps_the_session_while_the_stage_is_away(
    ws_setup, monkeypatch
):
    import app.ws.session_specific as session_specific

    monkeypatch.setattr(session_specific, "HOST_DISCONNECT_GRACE_SECONDS", GRACE)
    client, user_factory, session_factory, device_factory = ws_setup
    host = user_factory("host")
    session = session_factory(host_user_id=host.id)
    token = create_access_token(host)

    stage_cm, _stage = _connect_owner(
        client, session.session_id, device_factory(session.session_id), token
    )
    remote_cm, _remote = _connect_remote(client, session.session_id, token)
    stage_cm.__exit__(None, None, None)
    time.sleep(GRACE * 3)
    assert _session_is_active(session.session_id) is True
    remote_cm.__exit__(None, None, None)
    assert _wait_until_ended(session.session_id)

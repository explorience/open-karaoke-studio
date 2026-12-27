"""
One tab is the stage.

A second browser that opens `/stage` must not touch the song playing on the
first one. It waits, and becomes the stage when someone moves the stage to it
or when the stage's own tab is really gone.
"""

import time

import pytest
from tests.integration.test_ws_host_authority import (  # noqa: F401
    _collect_until,
    _connect_owner,
    _greeting,
    ws_setup,
)

import app.ws.stage as stage_module
from app.services.auth_service import create_access_token

GRACE = 0.2


@pytest.fixture
def stage_tabs(ws_setup, monkeypatch):  # noqa: F811
    """Opens stage tabs, all signed in as the session's host."""
    monkeypatch.setattr(stage_module, "STAGE_RELOAD_GRACE_SECONDS", GRACE)
    monkeypatch.setattr(stage_module, "STAGE_DROPPED_GRACE_SECONDS", GRACE)
    client, user_factory, session_factory, device_factory = ws_setup
    host = user_factory("host")
    session = session_factory(host_user_id=host.id)
    token = create_access_token(host)
    opened = []

    def open_tab(stage_id, **claim):
        manager, tab = _connect_owner(
            client, session.session_id, device_factory(session.session_id), token
        )
        opened.append(manager)
        tab.send_json({"type": "claim_stage", "stage_id": stage_id, **claim})
        return tab, lambda: (opened.remove(manager), manager.__exit__(None, None, None))

    open_tab.client = client
    open_tab.session = session
    open_tab.device_factory = device_factory
    yield open_tab
    for manager in list(opened):
        manager.__exit__(None, None, None)


def _role(tab):
    message = _collect_until(tab, "stage_role")[-1]
    return message["role"], message["stage_connected"]


def test_the_first_tab_is_the_stage(stage_tabs):
    tab, _ = stage_tabs("one")
    assert _role(tab) == ("active", True)


def test_a_second_tab_waits_and_the_stage_hears_nothing(stage_tabs):
    first, _ = stage_tabs("one")
    assert _role(first) == ("active", True)
    second, _ = stage_tabs("two")
    assert _role(second) == ("standby", True)

    first.send_json({"type": "join_performance"})
    seen = _collect_until(first, "performance_state")
    assert not [m for m in seen if m["type"] == "stage_role"]


def test_moving_the_stage_and_moving_it_back(stage_tabs):
    first, _ = stage_tabs("one")
    _role(first)
    second, _ = stage_tabs("two")
    _role(second)

    second.send_json({"type": "claim_stage", "stage_id": "two", "take": True})
    assert _role(second) == ("active", True)
    assert _role(first) == ("standby", True)

    first.send_json({"type": "claim_stage", "stage_id": "one", "take": True})
    assert _role(first) == ("active", True)
    assert _role(second) == ("standby", True)


def test_a_reloaded_stage_is_still_the_stage(stage_tabs):
    first, close_first = stage_tabs("one")
    _role(first)
    second, _ = stage_tabs("two")
    _role(second)

    close_first()
    assert _role(second) == ("standby", False)
    first, _ = stage_tabs("one")
    assert _role(first) == ("active", True)
    assert _role(second) == ("standby", True)

    # The place it was kept for doesn't get handed on afterwards.
    time.sleep(GRACE * 3)
    second.send_json({"type": "join_performance"})
    seen = _collect_until(second, "performance_state")
    assert not [m for m in seen if m["type"] == "stage_role"]


def test_a_reconnect_that_beats_the_old_sockets_close(stage_tabs):
    old, close_old = stage_tabs("one")
    _role(old)
    new, _ = stage_tabs("one", last_role="active")
    assert _role(new) == ("active", True)

    close_old()
    time.sleep(GRACE * 3)
    other, _ = stage_tabs("two")
    assert _role(other) == ("standby", True)


def test_a_waiting_tab_becomes_the_stage_when_it_is_gone(stage_tabs):
    first, close_first = stage_tabs("one")
    _role(first)
    second, _ = stage_tabs("two")
    _role(second)

    close_first()
    assert _role(second) == ("standby", False)
    assert _role(second) == ("active", True)


def test_a_tab_opened_after_the_stage_is_gone_is_the_stage(stage_tabs):
    first, close_first = stage_tabs("one")
    _role(first)
    close_first()
    # Another host socket keeps the session itself out of this.
    time.sleep(GRACE * 3)
    second, _ = stage_tabs("two")
    assert _role(second) == ("active", True)


def test_leaving_the_stage_hands_it_on_at_once(stage_tabs, monkeypatch):
    monkeypatch.setattr(stage_module, "STAGE_RELOAD_GRACE_SECONDS", 60)
    first, _ = stage_tabs("one")
    _role(first)
    second, _ = stage_tabs("two")
    _role(second)

    first.send_json({"type": "release_stage"})
    assert _role(second) == ("active", True)


def test_after_a_server_restart_the_running_stage_keeps_its_place(stage_tabs):
    waiting, _ = stage_tabs("two", last_role="standby")
    assert _role(waiting) == ("standby", False)
    newcomer, _ = stage_tabs("three")
    assert _role(newcomer) == ("standby", False)

    running, _ = stage_tabs("one", last_role="active")
    assert _role(running) == ("active", True)
    assert _role(waiting) == ("standby", True)


def test_after_a_server_restart_a_waiting_tab_takes_over_if_the_stage_is_gone(
    stage_tabs,
):
    waiting, _ = stage_tabs("two", last_role="standby")
    assert _role(waiting) == ("standby", False)
    assert _role(waiting) == ("active", True)


def test_player_reports_from_a_waiting_tab_are_ignored(stage_tabs):
    first, _ = stage_tabs("one")
    _role(first)
    first.send_json({"type": "song_ready", "songId": None, "duration": 200})
    first.send_json({"type": "update_player_state", "isPlaying": True})
    second, _ = stage_tabs("two")
    _role(second)

    second.send_json({"type": "update_player_state", "isPlaying": False})
    second.send_json({"type": "join_performance"})
    state = _collect_until(second, "performance_state")[-1]["state"]
    assert state["is_playing"] is True


def test_a_guest_cannot_claim_the_stage(stage_tabs):
    session_id = stage_tabs.session.session_id
    device_id = stage_tabs.device_factory(session_id)
    with stage_tabs.client.websocket_connect(f"/ws/session/{session_id}") as guest:
        guest.send_json({"type": "authenticate", "device_id": device_id})
        _greeting(guest)
        guest.send_json({"type": "claim_stage", "stage_id": "guest", "take": True})
        assert guest.receive_json()["type"] == "permission_denied"

    first, _ = stage_tabs("one")
    assert _role(first) == ("active", True)

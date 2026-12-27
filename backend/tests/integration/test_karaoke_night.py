"""
A night of karaoke, simulated end to end: one TV, a room of phones, and every
button the night can press.

Each rotation rule has its own unit test in tests/api/test_turn.py. This file
tests them together, through the real routes and the session WebSocket, the way
the TV, the phones and the Live page call them:

- `RotationModel` is what the rules say should happen: the "What moves the
  pointer" table in docs/domains/sessions-realtime.md, written out in plain
  Python. It is deliberately not built from turn_service, so a combination of
  moves the unit tests never tried shows up as a disagreement.
- `Night` drives the app. After every step it checks the server against the
  model (who is up, with which song, the play order, the ribbon), checks that
  the TV's `queue_updated` says the same as a fresh GET, and that what the
  handoff screen plays and what Next plays agree when they should.
- The story tests walk through the cases by name. The random nights throw
  thousands of mixed steps at it from fixed seeds, so a failure always
  replays the same way.

Set NIGHT_LOG=/some/dir to write each night's play-by-play there.
"""

from __future__ import annotations

import os
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from tests.conftest import create_test_app

import app.db.models as models
from app.db.database import SessionLocal
from app.limiter import limiter
from app.services.auth_service import create_access_token

SONG_LENGTH = 200.0

# ---------------------------------------------------------------------------
# The model: what the rules say
# ---------------------------------------------------------------------------


@dataclass
class _Person:
    id: int
    name: str
    seat: int
    active: bool = True


@dataclass
class _Item:
    id: int
    performer_id: int
    title: str


class RotationModel:
    """The rotation as the rules describe it, with no database.

    Ids come from the server (they're not what's under test); seats, the
    pointer, the bump and the play order are all worked out here.
    """

    def __init__(self) -> None:
        self.people: Dict[int, _Person] = {}
        self.pointer: Optional[int] = None
        self.bumped: Optional[int] = None
        self.pending: Dict[int, _Item] = {}
        self.current: Optional[_Item] = None
        # The loaded song: has it played, and the pointer around its /play.
        self.started = True
        self.ready = False
        # The loaded song has reached 90%: nothing more for it to do.
        self.logged = False
        self.before: Optional[int] = None
        self.after: Optional[int] = None

    # -- roster --------------------------------------------------------------

    def _next_seat(self) -> int:
        return max((p.seat for p in self.people.values()), default=-1) + 1

    def resolve(self, performer_id: int, name: str) -> None:
        """A name joins: new at the end of the circle, or a removed person
        rejoining at the end with a fresh seat."""
        person = self.people.get(performer_id)
        if person is None:
            self.people[performer_id] = _Person(performer_id, name, self._next_seat())
        elif not person.active:
            person.active = True
            person.seat = self._next_seat()

    def circle(self) -> List[_Person]:
        return sorted(
            (p for p in self.people.values() if p.active), key=lambda p: (p.seat, p.id)
        )

    def holder(self, circle: Optional[List[_Person]] = None) -> Optional[_Person]:
        circle = self.circle() if circle is None else circle
        if not circle:
            return None
        if self.pointer is None:
            return circle[0]
        for person in circle:
            if person.id == self.pointer:
                return person
        pointed = self.people.get(self.pointer)
        if pointed is not None:
            for person in circle:
                if person.seat > pointed.seat:
                    return person
        return circle[0]

    def _point_after(self, circle: List[_Person], person: _Person) -> None:
        self.pointer = circle[(circle.index(person) + 1) % len(circle)].id

    def _seat_before(self, person: _Person, holder: _Person) -> None:
        seat = holder.seat
        for other in self.people.values():
            if other.id != person.id and other.seat >= seat:
                other.seat += 1
        person.seat = seat

    # -- reading -------------------------------------------------------------

    def upcoming(self) -> List[int]:
        """Play order: a live bump first, then lap by lap from the holder."""
        circle = self.circle()
        ids = {p.id for p in circle}
        songs: Dict[int, List[_Item]] = {p.id: [] for p in circle}
        bumped = None
        for item in sorted(self.pending.values(), key=lambda i: i.id):
            if item.id == self.bumped:
                bumped = item
            elif item.performer_id in ids:
                songs[item.performer_id].append(item)
        if bumped is not None and bumped.performer_id not in ids:
            bumped = None

        order: List[int] = [bumped.id] if bumped else []
        if not circle:
            return order
        holder = self.holder(circle)
        index = circle.index(holder) if holder else 0
        if (
            bumped is not None
            and holder is not None
            and bumped.performer_id == holder.id
        ):
            index += 1
        remaining = sum(len(q) for q in songs.values())
        while remaining:
            queue = songs[circle[index % len(circle)].id]
            index += 1
            if queue:
                order.append(queue.pop(0).id)
                remaining -= 1
        return order

    def turn(self) -> dict:
        """kind, performerId, itemId and the ribbon, as the payload carries them."""
        circle = self.circle()
        holder = self.holder(circle)
        ribbon = circle
        if holder is not None:
            i = circle.index(holder)
            ribbon = circle[i:] + circle[:i]
        upcoming = self.upcoming()
        result = {"circle": [p.id for p in ribbon]}
        if self.bumped is not None and upcoming and upcoming[0] == self.bumped:
            item = self.pending[self.bumped]
            return {
                **result,
                "kind": "queued",
                "performerId": item.performer_id,
                "itemId": item.id,
            }
        if holder is not None:
            theirs = next(
                (i for i in upcoming if self.pending[i].performer_id == holder.id), None
            )
            kind = "queued" if theirs is not None else "empty_seat"
            return {**result, "kind": kind, "performerId": holder.id, "itemId": theirs}
        return {**result, "kind": "open", "performerId": None, "itemId": None}

    # -- moves ---------------------------------------------------------------

    def add(self, item_id: int, performer_id: int, name: str, title: str) -> None:
        self.resolve(performer_id, name)
        self.pending[item_id] = _Item(item_id, performer_id, title)

    def _drop_bump_if(self, item_id: int) -> None:
        if self.bumped == item_id:
            self.bumped = None

    def give_back(self) -> None:
        """Once per song: giving back clears `after`."""
        if self.started:
            return
        if self.before is None or self.after is None or self.before == self.after:
            return
        if self.pointer != self.after:
            return
        person = self.people.get(self.before)
        if person is None or not person.active:
            return
        self.pointer = self.before
        self.after = None

    def retake(self) -> None:
        """Only the holder's own song moves the pointer, so redoing it is
        moving on from the holder."""
        if self.before is None or self.after is not None:
            return
        if self.pointer != self.before:
            return
        person = self.people.get(self.before)
        if person is None or not person.active:
            return
        self._point_after(self.circle(), person)
        self.after = self.pointer

    def play(self, item_id: int) -> None:
        """POST /play: the previous song leaves, this one is loaded, the turn moves."""
        item = self.pending.pop(item_id)
        if self.current is not None:
            self.give_back()
            self._drop_bump_if(self.current.id)
        self.current = item
        self.started = False
        self.ready = False
        self.logged = False

        holder_before = self.holder()
        was_bumped = self.bumped == item.id
        if was_bumped:
            self.bumped = None
        person = self.people.get(item.performer_id)
        if person is not None and person.active:
            circle = self.circle()
            holder = self.holder(circle)
            if holder is None or holder.id == person.id:
                if holder is None:
                    self.pointer = None
                else:
                    self._point_after(circle, holder)
            elif was_bumped:
                pass
            else:
                self._seat_before(person, holder)
                self.pointer = holder.id
        self.before = holder_before.id if holder_before else None
        self.after = self.pointer

    def song_ready(self) -> None:
        self.ready = True

    def press_play(self) -> None:
        if self.ready and not self.started:
            self.started = True
            self.retake()

    def reach_ninety_percent(self) -> None:
        if self.current is not None and self.ready:
            self.logged = True

    def song_failed(self) -> None:
        self.ready = False
        self.give_back()

    def _unload(self) -> None:
        self.current = None
        self.started = True
        self.ready = False
        self.before = None
        self.after = None

    def stop_song(self) -> None:
        """POST /skip: the song stops and nothing replaces it."""
        if self.current is not None:
            self.give_back()
            self._drop_bump_if(self.current.id)
        self._unload()

    def delete(self, item_id: int) -> None:
        if self.current is not None and self.current.id == item_id:
            self.give_back()
            self._unload()
        else:
            self.pending.pop(item_id)
        self._drop_bump_if(item_id)

    def bump(self, item_id: int) -> None:
        self.bumped = item_id

    def skip_turn(self) -> None:
        turn = self.turn()
        holder = self.holder()
        if self.bumped is not None and turn["itemId"] == self.bumped:
            self.bumped = None
            if holder is None or self.pending[turn["itemId"]].performer_id != holder.id:
                return
        if holder is None:
            self.pointer = None
            return
        self._point_after(self.circle(), holder)

    def insert(self, performer_id: int, name: str) -> None:
        self.resolve(performer_id, name)
        person = self.people[performer_id]
        circle = [p for p in self.circle() if p.id != performer_id]
        holder = self.holder(circle)
        person.active = True
        if holder is not None:
            self._seat_before(person, holder)
        self.pointer = performer_id

    def remove(self, performer_id: int) -> Optional[int]:
        """Returns whose turn it is afterwards, as the route answers."""
        circle = self.circle()
        holder = self.holder(circle)
        person = self.people[performer_id]
        person.active = False
        if self.bumped is not None:
            bumped = self.pending.get(self.bumped)
            if bumped is not None and bumped.performer_id == performer_id:
                self.bumped = None
        if holder is not None and holder.id == performer_id:
            rest = [p for p in circle if p.id != performer_id]
            if not rest:
                self.pointer = None
            else:
                after = next((p for p in rest if p.seat > person.seat), rest[0])
                self.pointer = after.id
        return self.turn()["performerId"]

    def restore(self, performer_id: int, expected_holder: Optional[int]) -> None:
        person = self.people[performer_id]
        if person.active:
            return
        point_back = (
            expected_holder is not None
            and expected_holder == self.turn()["performerId"]
        )
        person.active = True
        if point_back:
            self.pointer = performer_id


# ---------------------------------------------------------------------------
# The night: the real app, driven like the TV and the phones drive it
# ---------------------------------------------------------------------------


class Phone:
    def __init__(self, name: str, headers: dict):
        self.name = name
        self.headers = headers


def _drain(websocket) -> List[dict]:
    """Everything the server has sent this socket so far.

    `join_queue_room` always gets a `queue_joined` reply, and the server answers
    a socket's messages in order, so every broadcast sent before it is already
    queued ahead of the reply. Nothing blocks waiting for a message that never
    comes.
    """
    websocket.send_json({"type": "join_queue_room"})
    seen = []
    while True:
        message = websocket.receive_json()
        if message.get("type") == "queue_joined":
            return seen
        seen.append(message)


class Night:
    """One session on the real app: the TV's socket, phones, the model, and a
    play-by-play log."""

    def __init__(self, client: TestClient, host: models.User, songs: List[str]):
        self.client = client
        self.host_headers = {"Authorization": f"Bearer {create_access_token(host)}"}
        self.host_token = create_access_token(host)
        self.songs = songs
        self.model = RotationModel()
        self.log: List[str] = []
        self.phones: Dict[str, Phone] = {}
        self.titles: Dict[int, str] = {}
        self.queue: dict = {}
        self.step_no = 0
        self.extra_songs = 0  # bumps, which don't take anyone's turn

        response = client.post(
            "/api/sessions/my",
            headers=self.host_headers,
            json={
                "device_type": "stage",
                "queue_order_mode": "rotation",
                "include_host_in_roster": False,
                "on_existing": "replace",
            },
        )
        assert response.status_code == 201, response.text
        self.code = response.json()["session_id"]
        self._stage_cm = client.websocket_connect(f"/ws/session/{self.code}")
        self.stage = self._stage_cm.__enter__()
        self.stage.send_json(
            {
                "type": "authenticate",
                "device_id": response.json()["device_id"],
                "token": self.host_token,
            }
        )
        while self.stage.receive_json().get("type") != "session_connected":
            pass
        self._watcher_cm = None
        self.watcher = None
        self._watcher_fresh = False
        self.check("The TV starts the night")

    def close(self) -> None:
        if self._watcher_cm is not None:
            self._watcher_cm.__exit__(None, None, None)
        self._stage_cm.__exit__(None, None, None)

    # -- helpers ---------------------------------------------------------------

    def name_of(self, performer_id: Optional[int]) -> str:
        if performer_id is None:
            return "nobody"
        person = self.model.people.get(performer_id)
        return person.name if person else f"#{performer_id}"

    def _roster_id(self, name: str) -> int:
        response = self.client.get(
            f"/api/sessions/{self.code}/performers", headers=self.host_headers
        )
        assert response.status_code == 200, response.text
        for row in response.json():
            if row["name"].strip().lower() == name.strip().lower():
                return row["id"]
        raise AssertionError(f"{name} isn't on the roster")

    def _q(self, path: str = "") -> str:
        return f"/api/karaoke-queue{path}?session_code={self.code}"

    def _fail(self, problem: str) -> None:
        tail = "\n".join(self.log[-30:])
        raise AssertionError(f"{problem}\n\nThe night so far (last 30 lines):\n{tail}")

    def _describe(self) -> str:
        turn = self.queue["turn"]
        up = self.name_of(turn["performerId"])
        if turn["kind"] == "queued":
            up += f" — {self.titles.get(turn['itemId'], '?')}"
        elif turn["kind"] == "empty_seat":
            up += " — no song yet (empty seat)"
        order = ", ".join(
            f"{self.name_of(i['performerId'])}" for i in self.queue["upcoming"]
        )
        now = self.queue["current"]
        playing = (
            f"{self.name_of(now['performerId'])} — {self.titles.get(now['id'], '?')}"
            if now
            else "nothing"
        )
        return (
            f"      loaded: {playing}\n      up next: {up}\n      then: {order or '—'}"
        )

    # -- the check after every step -------------------------------------------

    def check(self, what: str) -> None:
        self.step_no += 1
        self.log.append(f"{self.step_no:4}. {what}")

        broadcasts = [m for m in _drain(self.stage) if m.get("type") == "queue_updated"]
        response = self.client.get(self._q(), headers=self.host_headers)
        assert response.status_code == 200, response.text
        self.queue = response.json()
        self.log.append(self._describe())

        if broadcasts:
            told = broadcasts[-1]
            for key in ("current", "upcoming", "turn"):
                if told.get(key) != self.queue[key]:
                    self._fail(
                        f"The TV's last queue_updated disagrees with GET on {key!r}:\n"
                        f"  broadcast: {told.get(key)}\n  GET:       {self.queue[key]}"
                    )
        if self._watcher_fresh:
            # It opened after this step's broadcast went out.
            _drain(self.watcher)
            self._watcher_fresh = False
        elif self.watcher is not None:
            # A phone in the room hears the same broadcasts as the TV.
            heard = [
                m for m in _drain(self.watcher) if m.get("type") == "queue_updated"
            ]
            if len(heard) != len(broadcasts):
                self._fail(
                    f"The TV got {len(broadcasts)} queue_updated, a phone got {len(heard)}"
                )

        expected = self.model.turn()
        turn = self.queue["turn"]
        got = {
            "kind": turn["kind"],
            "performerId": turn["performerId"],
            "itemId": turn["itemId"],
            "circle": [p["id"] for p in turn["circle"]],
        }
        if got != expected:
            self._fail(
                "Whose turn it is doesn't match the rules:\n"
                f"  server: {turn['kind']} {self.name_of(turn['performerId'])} "
                f"item {turn['itemId']} ribbon {[self.name_of(i) for i in got['circle']]}\n"
                f"  rules:  {expected['kind']} {self.name_of(expected['performerId'])} "
                f"item {expected['itemId']} ribbon "
                f"{[self.name_of(i) for i in expected['circle']]}"
            )

        order = [i["id"] for i in self.queue["upcoming"]]
        if order != self.model.upcoming():
            self._fail(
                "Play order doesn't match the rules:\n"
                f"  server: {[self.name_of(self.model.pending[i].performer_id) for i in order if i in self.model.pending]}\n"
                f"  rules:  {[self.name_of(self.model.pending[i].performer_id) for i in self.model.upcoming()]}"
            )

        current = self.queue["current"]
        if (current and current["id"]) != (
            self.model.current.id if self.model.current else None
        ):
            self._fail(f"Loaded song is {current}, rules say {self.model.current}")

        # The handoff screen plays the turn's song; Next and the Live page's
        # Skip play upcoming[0]. When the turn has a song they must be the same.
        if turn["kind"] == "queued" and order and order[0] != turn["itemId"]:
            self._fail(
                f"Handoff would play item {turn['itemId']}, Next would play {order[0]}"
            )
        if turn["kind"] == "open" and self.model.circle():
            self._fail("The turn is 'open' while people are in the circle")

    # -- phones ----------------------------------------------------------------

    def join(self, name: str) -> Phone:
        """A phone scans the QR code and types a name."""
        response = self.client.post(
            "/api/sessions/join-by-code",
            json={"code": self.code, "display_name": name},
        )
        assert response.status_code == 200, response.text
        device = response.json()["device_id"]
        phone = Phone(name, {"X-Session-ID": self.code, "X-Device-ID": device})
        self.phones[name.lower()] = phone
        self.model.resolve(self._roster_id(name), name)
        if self.watcher is None:
            self._watcher_cm = self.client.websocket_connect(f"/ws/session/{self.code}")
            self.watcher = self._watcher_cm.__enter__()
            self.watcher.send_json({"type": "authenticate", "device_id": device})
            while self.watcher.receive_json().get("type") != "session_connected":
                pass
            self._watcher_fresh = True
        self.check(f"{name} joins from a phone")
        return phone

    def queue_song(self, name: str, from_tv: bool = False) -> int:
        """A phone (or the TV's confirm screen) queues a song under a name."""
        title = self.songs[len(self.titles) % len(self.songs)]
        phone = self.phones.get(name.lower())
        headers = self.host_headers if (from_tv or phone is None) else phone.headers
        response = self.client.post(
            self._q(), headers=headers, json={"songId": title, "singer": name}
        )
        assert response.status_code == 201, response.text
        body = response.json()
        self.titles[body["id"]] = title
        performer_id = body.get("performerId") or self._roster_id(name)
        self.model.add(body["id"], performer_id, name, title)
        where = "the TV" if (from_tv or phone is None) else "their phone"
        self.check(f"{name} queues {title!r} from {where}")
        return body["id"]

    # -- the TV ----------------------------------------------------------------

    def _post_play(self, item_id: int) -> None:
        response = self.client.post(
            self._q(f"/{item_id}/play"), headers=self.host_headers
        )
        assert response.status_code == 200, response.text
        self.model.play(item_id)

    def handoff_play(self) -> bool:
        """Enter on the handoff screen: the turn's song. False on an empty seat."""
        turn = self.queue["turn"]
        if turn["kind"] != "queued":
            return False
        item = turn["itemId"]
        who = self.name_of(turn["performerId"])
        self._post_play(item)
        self.check(f"Handoff screen: start {who}'s {self.titles[item]!r}")
        return True

    def next_button(self, why: str = "⏭ Next") -> bool:
        """The transport's ⏭ (also the Live page's Skip): plays upcoming[0]."""
        if not self.queue["upcoming"]:
            return False
        item = self.queue["upcoming"][0]
        self._post_play(item["id"])
        self.check(
            f"{why}: plays {self.name_of(item['performerId'])}'s {self.titles[item['id']]!r}"
        )
        return True

    def rail_play(self, item_id: int) -> None:
        """▶ on a song in the queue rail, out of order."""
        who = self.name_of(self.model.pending[item_id].performer_id)
        self._post_play(item_id)
        self.check(f"Queue rail ▶: start {who}'s {self.titles[item_id]!r} out of order")

    def sing_it_now(self, name: str) -> None:
        """The TV's confirm screen: "Sing it now" under a name (add, then play)."""
        item = self.queue_song(name, from_tv=True)
        self._post_play(item)
        self.check(f"Sing it now: {name} starts {self.titles[item]!r}")

    def stage_says(self, message: dict) -> None:
        self.stage.send_json(message)

    def song_starts(self) -> None:
        """Stems decoded, countdown done, music playing."""
        song_id = self.queue["current"]["songId"]
        self.stage_says(
            {"type": "song_ready", "songId": song_id, "duration": SONG_LENGTH}
        )
        self.model.song_ready()
        self.stage_says({"type": "playback_play"})
        self.model.press_play()
        self.check("The song starts playing")

    def song_halfway(self) -> None:
        self.stage_says(
            {
                "type": "update_player_state",
                "isPlaying": True,
                "currentTime": SONG_LENGTH * 0.5,
                "duration": SONG_LENGTH,
            }
        )
        self.check("…halfway through")

    def song_finishes(self) -> None:
        self.stage_says(
            {
                "type": "update_player_state",
                "isPlaying": True,
                "currentTime": SONG_LENGTH * 0.95,
                "duration": SONG_LENGTH,
            }
        )
        self.model.reach_ninety_percent()
        self.check("…the song plays to the end (counts as sung)")

    def song_fails(self) -> None:
        self.stage_says({"type": "song_failed"})
        self.model.song_failed()
        self.check("The song's audio fails to load (song_failed)")

    def try_again_works(self) -> None:
        self.song_starts()

    def stop_song(self) -> None:
        """The Live page's Skip with nothing after it: POST /skip."""
        response = self.client.post(self._q("/skip"), headers=self.host_headers)
        assert response.status_code == 200, response.text
        self.model.stop_song()
        self.check("Live page: stop the song (nothing to play next)")

    def delete(self, item_id: int) -> None:
        who = self.name_of(
            (self.model.pending.get(item_id) or self.model.current).performer_id
        )
        response = self.client.delete(self._q(f"/{item_id}"), headers=self.host_headers)
        assert response.status_code == 200, response.text
        self.model.delete(item_id)
        self.check(f"Remove {who}'s {self.titles[item_id]!r} from the queue")

    def bump(self, item_id: int) -> None:
        who = self.name_of(self.model.pending[item_id].performer_id)
        response = self.client.post(
            self._q(f"/{item_id}/bump"), headers=self.host_headers
        )
        assert response.status_code == 200, response.text
        self.model.bump(item_id)
        self.check(f"Bump {who}'s {self.titles[item_id]!r} to sing next")

    # -- the handoff screen's buttons (anyone in the room) ----------------------

    def skip_turn(self, expected: Optional[int] = "current") -> int:  # type: ignore[assignment]
        if expected == "current":
            expected = self.queue["turn"]["performerId"]
        who = self.name_of(self.queue["turn"]["performerId"])
        response = self.client.post(
            f"/api/sessions/{self.code}/turn/skip",
            headers=self.host_headers,
            json={"expected_performer_id": expected},
        )
        if response.status_code == 200:
            self.model.skip_turn()
            self.check(f"Skip my turn ({who})")
        return response.status_code

    def add_performer(self, name: str) -> None:
        response = self.client.post(
            f"/api/sessions/{self.code}/turn/insert",
            headers=self.host_headers,
            json={
                "name": name,
                "expected_performer_id": self.queue["turn"]["performerId"],
            },
        )
        assert response.status_code == 201, response.text
        self.model.insert(response.json()["id"], name)
        self.check(f"Add performer: {name} goes up now")

    def remove_from_rotation(self, name: str) -> Optional[int]:
        performer = self._roster_id(name)
        response = self.client.post(
            f"/api/sessions/{self.code}/performers/{performer}/remove",
            headers=self.host_headers,
            json={"expected_performer_id": self.queue["turn"]["performerId"]},
        )
        assert response.status_code == 200, response.text
        holder = self.model.remove(performer)
        assert response.json()["holder_id"] == holder, (
            response.json()["holder_id"],
            holder,
        )
        self.check(f"Remove {name} from the rotation")
        return holder

    def undo_remove(self, name: str, holder: Optional[int]) -> None:
        performer = next(
            p.id for p in self.model.people.values() if p.name.lower() == name.lower()
        )
        response = self.client.post(
            f"/api/sessions/{self.code}/performers/{performer}/restore",
            headers=self.host_headers,
            json={"expected_holder_id": holder},
        )
        assert response.status_code == 200, response.text
        self.model.restore(performer, holder)
        self.check(f"Undo: {name} is back in the rotation")

    # -- reading the turn --------------------------------------------------------

    @property
    def up(self) -> str:
        return self.name_of(self.queue["turn"]["performerId"])

    @property
    def order(self) -> List[str]:
        return [self.name_of(i["performerId"]) for i in self.queue["upcoming"]]

    def sing(self) -> str:
        """Between songs: whoever's up sings their song all the way through.
        Returns who sang."""
        who = self.up
        assert self.handoff_play(), f"{who} has no song"
        self.song_starts()
        self.song_finishes()
        return who

    def write_log(self, name: str) -> None:
        folder = os.environ.get("NIGHT_LOG")
        if folder:
            Path(folder).mkdir(parents=True, exist_ok=True)
            (Path(folder) / f"{name}.txt").write_text("\n".join(self.log) + "\n")


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

SONG_TITLES = [
    "Africa",
    "Mr. Brightside",
    "Dancing Queen",
    "Valerie",
    "Toxic",
    "Wonderwall",
    "Zombie",
    "Teenage Dirtbag",
    "I Will Survive",
    "Livin' on a Prayer",
    "Take On Me",
    "Rebel Rebel",
]


@pytest.fixture
def night_factory(request):
    previous = limiter.enabled
    limiter.enabled = False
    app = create_test_app()
    db = SessionLocal()
    for title in SONG_TITLES:
        db.add(
            models.DbSong(
                id=title,
                title=title,
                artist="Somebody",
                duration=SONG_LENGTH,
                source="upload",
            )
        )
    db.commit()

    nights: List[Night] = []
    with (
        patch("app.api.karaoke_queue.update_queued_song"),
        TestClient(app) as client,
    ):

        def make() -> Night:
            # Each night its own host: one host's second session replaces the first.
            host = models.User(
                username=f"host{len(nights)}", is_host=True, is_admin=False
            )
            host.set_password("irrelevant")
            db.add(host)
            db.commit()
            db.refresh(host)
            night = Night(client, host, SONG_TITLES)
            nights.append(night)
            return night

        try:
            yield make
        finally:
            for index, night in enumerate(nights):
                night.write_log(f"{request.node.name}-{index}")
                night.close()
            db.close()
            limiter.enabled = previous


# ---------------------------------------------------------------------------
# Stories: the cases one at a time
# ---------------------------------------------------------------------------


def _room(night: Night, *names: str) -> None:
    for name in names:
        night.join(name)
    for name in names:
        night.queue_song(name)


def test_a_plain_night_goes_round_in_join_order(night_factory):
    night = night_factory()
    _room(night, "Ana", "Ben", "Cat", "Dev")
    for name in ("Ana", "Ben", "Cat", "Dev"):
        night.queue_song(name)

    sang = [night.sing() for _ in range(8)]

    assert sang == ["Ana", "Ben", "Cat", "Dev"] * 2
    assert night.queue["turn"]["kind"] == "empty_seat"
    assert night.up == "Ana"


def test_next_mid_song_gives_the_mic_to_whoever_is_next(night_factory):
    """⏭ halfway through Ben's song: Cat sings, Ben's turn is spent, and the
    lap carries on from Cat."""
    night = night_factory()
    _room(night, "Ana", "Ben", "Cat", "Dev")
    for name in ("Ana", "Ben", "Cat", "Dev"):
        night.queue_song(name)
    night.sing()  # Ana
    night.handoff_play()  # Ben
    night.song_starts()
    night.song_halfway()

    night.next_button()

    assert night.queue["current"]["performerId"] == night._roster_id("Cat")
    night.song_starts()
    night.song_finishes()
    assert [night.sing() for _ in range(4)] == ["Dev", "Ana", "Ben", "Cat"]


def _ready_for_lap_two(night: Night, *names: str) -> None:
    """Everyone has sung once and has one song queued: the middle of a night."""
    _room(night, *names)
    for _ in names:
        night.sing()
    for name in names:
        night.queue_song(name)


def test_next_during_the_countdown_in_the_first_lap(night_factory):
    """Next pressed before Ben's song plays: Ben's song is gone (Next replaces
    it), but his turn isn't. Cat's song is out of turn, so she's seated ahead
    of Ben and Ben is still up, with his next song."""
    night = night_factory()
    _room(night, "Ana", "Ben", "Cat", "Dev")
    for name in ("Ana", "Ben", "Cat", "Dev"):
        night.queue_song(name)
    night.sing()  # Ana
    night.handoff_play()  # Ben, loaded, never plays

    night.next_button()  # Cat's song replaces it

    night.song_starts()
    night.song_finishes()
    assert [night.sing() for _ in range(3)] == ["Ben", "Dev", "Ana"]


def test_next_during_the_countdown_later_in_the_night(night_factory):
    """The same Next in lap two: Ben's only song is gone, but his turn isn't.
    Cat is seated just ahead of him and Ben is still up, to pick another."""
    night = night_factory()
    _ready_for_lap_two(night, "Ana", "Ben", "Cat", "Dev")
    night.sing()  # Ana
    night.handoff_play()  # Ben, loaded, never plays

    night.next_button()  # Cat's song replaces it
    night.song_starts()
    night.song_finishes()

    assert night.up == "Ben"
    assert night.queue["turn"]["kind"] == "empty_seat"
    assert [p["name"] for p in night.queue["turn"]["circle"]] == [
        "Ben",
        "Dev",
        "Ana",
        "Cat",
    ]


def test_playing_from_the_rail_out_of_order(night_factory):
    """Ana is up, the host starts Cat's song from the rail. Cat is seated just
    ahead of Ana, who is still up: everyone waits that one song and no more,
    and Cat's later turn this lap is the one she took early."""
    night = night_factory()
    _room(night, "Ana", "Ben", "Cat", "Dev")
    night.sing()  # one lap first: the middle of a night
    night.sing()
    night.sing()
    night.sing()
    for name in ("Ana", "Ben", "Cat", "Dev"):
        night.queue_song(name)
    assert night.up == "Ana"

    cats = next(
        i["id"]
        for i in night.queue["upcoming"]
        if night.name_of(i["performerId"]) == "Cat"
    )
    night.rail_play(cats)
    night.song_starts()
    night.song_finishes()

    assert night.up == "Ana"
    assert night.order == ["Ana", "Ben", "Dev"]
    assert [p["name"] for p in night.queue["turn"]["circle"]] == [
        "Ana",
        "Ben",
        "Dev",
        "Cat",
    ]


def test_a_song_that_fails_to_load_keeps_the_turn(night_factory):
    night = night_factory()
    _room(night, "Ana", "Ben", "Cat")
    night.queue_song("Ben")
    night.sing()  # Ana
    night.handoff_play()  # Ben's first

    night.song_fails()

    assert night.up == "Ben"
    night.handoff_play()  # Ben's second song, after the failed one
    night.song_starts()
    night.song_finishes()
    assert night.up == "Cat"


def test_a_failed_song_that_works_on_try_again(night_factory):
    night = night_factory()
    _room(night, "Ana", "Ben", "Cat")
    night.handoff_play()  # Ana
    night.song_fails()
    assert night.up == "Ana"

    night.try_again_works()

    assert night.up == "Ben"


def test_a_walk_up_sings_before_the_lap_wraps(night_factory):
    night = night_factory()
    _room(night, "Ana", "Ben", "Cat")
    for name in ("Ana", "Ben", "Cat"):
        night.queue_song(name)
    night.sing()  # Ana

    night.join("Eve")
    night.queue_song("Eve")

    assert night.order[:4] == ["Ben", "Cat", "Eve", "Ana"]
    assert [night.sing() for _ in range(4)] == ["Ben", "Cat", "Eve", "Ana"]


def test_sing_it_now_for_a_walk_up_keeps_the_holder_up(night_factory):
    """The TV's confirm screen, "Someone else…" → Zoe → Sing it now, while it's
    Ben's turn: Zoe is seated just ahead of Ben, and Ben is still next."""
    night = night_factory()
    _room(night, "Ana", "Ben", "Cat")
    night.sing()  # Ana

    night.sing_it_now("Zoe")
    night.song_starts()
    night.song_finishes()

    assert night.up == "Ben"
    assert [p["name"] for p in night.queue["turn"]["circle"]] == [
        "Ben",
        "Cat",
        "Ana",
        "Zoe",
    ]


def test_empty_seat_then_skip_my_turn(night_factory):
    night = night_factory()
    _room(night, "Ana", "Ben", "Cat")
    night.sing()  # Ana
    night.sing()  # Ben
    night.sing()  # Cat
    night.queue_song("Ben")
    assert night.queue["turn"]["kind"] == "empty_seat"
    assert night.up == "Ana"

    assert night.skip_turn() == 200

    assert night.up == "Ben"


def test_two_screens_tap_skip_at_once_and_only_one_lands(night_factory):
    night = night_factory()
    _room(night, "Ana", "Ben", "Cat")
    ana = night.queue["turn"]["performerId"]

    assert night.skip_turn(expected=ana) == 200
    assert night.skip_turn(expected=ana) == 409  # the second tap saw Ana too

    assert night.up == "Ben"


def test_remove_and_undo_put_everything_back(night_factory):
    night = night_factory()
    _room(night, "Ana", "Ben", "Cat")

    holder = night.remove_from_rotation("Ana")
    assert night.up == "Ben"
    night.undo_remove("Ana", holder)

    assert night.up == "Ana"
    assert night.order == ["Ana", "Ben", "Cat"]


def test_bump_is_an_extra_song(night_factory):
    night = night_factory()
    _room(night, "Ana", "Ben", "Cat")
    night.queue_song("Cat")
    cats_second = max(
        i["id"]
        for i in night.queue["upcoming"]
        if night.name_of(i["performerId"]) == "Cat"
    )

    night.bump(cats_second)
    assert night.up == "Cat"
    night.handoff_play()
    night.song_starts()
    night.song_finishes()

    assert night.up == "Ana"


def test_stop_the_last_song_then_carry_on(night_factory):
    night = night_factory()
    _room(night, "Ana", "Ben")
    night.sing()
    night.handoff_play()  # Ben
    night.song_starts()
    night.song_halfway()

    night.stop_song()

    assert night.queue["current"] is None
    assert night.up == "Ana"


def test_a_phone_joining_tells_the_tv(night_factory):
    """The TV's "Who's here" panel and rotation ribbon refresh on
    `roster_updated` / `queue_updated`. A phone joining by code changes the
    roster, so the TV has to hear about it."""
    night = night_factory()
    night.join("Ana")
    _drain(night.stage)

    night.client.post(
        "/api/sessions/join-by-code", json={"code": night.code, "display_name": "Ben"}
    )

    told = {m.get("type") for m in _drain(night.stage)}
    assert told & {
        "roster_updated",
        "queue_updated",
    }, f"The TV heard {told or 'nothing'} when Ben joined"


def test_two_sessions_never_hear_each_other(night_factory):
    ours = night_factory()
    theirs = night_factory()
    _room(theirs, "Xan", "Yul")
    _drain(theirs.stage)

    _room(ours, "Ana", "Ben")
    ours.sing()
    ours.skip_turn()

    heard = [m.get("type") for m in _drain(theirs.stage)]
    assert "queue_updated" not in heard, heard
    assert theirs.order == ["Xan", "Yul"]


# ---------------------------------------------------------------------------
# Random nights: every button, in any order, against the rules
# ---------------------------------------------------------------------------

NAMES = ["Ana", "Ben", "Cat", "Dev", "Eve", "Fin", "Gus", "Hal", "Ivy", "Jo"]


def _random_step(night: Night, rng: random.Random) -> None:
    model = night.model
    people = list(model.people.values())
    active = [p for p in people if p.active]
    upcoming = [i["id"] for i in night.queue["upcoming"]]
    newcomers = [n for n in NAMES if n.lower() not in {p.name.lower() for p in people}]

    actions: List[tuple] = []

    def add(weight: int, action: Callable[[], object]) -> None:
        actions.append((weight, action))

    if newcomers:
        add(3, lambda: night.join(rng.choice(newcomers)))
        add(1, lambda: night.queue_song(rng.choice(newcomers), from_tv=True))
    if people:
        add(20, lambda: night.queue_song(rng.choice(people).name))
    if night.queue["turn"]["kind"] == "queued":
        add(20, night.handoff_play)
    if model.current is not None and not model.started:
        add(14, night.song_starts)
        add(2, night.song_fails)
    if model.current is not None and model.started and not model.logged:
        add(10, night.song_finishes)
        add(3, night.song_halfway)
    if upcoming:
        add(4, night.next_button)
        add(3, lambda: night.rail_play(rng.choice(upcoming)))
        add(2, lambda: night.bump(rng.choice(upcoming)))
        add(2, lambda: night.delete(rng.choice(upcoming)))
    if model.current is not None:
        add(1, night.stop_song)
        add(1, lambda: night.delete(model.current.id))
    if night.queue["turn"]["performerId"] is not None:
        add(4, night.skip_turn)
        add(1, lambda: night.skip_turn(expected=-1))  # a stale screen: 409
    if newcomers and active:
        add(1, lambda: night.add_performer(rng.choice(newcomers)))
    if len(active) > 1:

        def remove_maybe_undo() -> None:
            name = rng.choice(active).name
            holder = night.remove_from_rotation(name)
            if rng.random() < 0.5:
                night.undo_remove(name, holder)

        add(2, remove_maybe_undo)
    removed = [p for p in people if not p.active]
    if removed:
        # Rejoining any way but Undo: queue a song under their name.
        add(1, lambda: night.queue_song(rng.choice(removed).name))

    weights = [w for w, _ in actions]
    rng.choices([a for _, a in actions], weights)[0]()


@pytest.mark.parametrize("seed", range(40))
def test_random_night_follows_the_rules(night_factory, seed):
    rng = random.Random(seed)
    night = night_factory()
    for name in rng.sample(NAMES, rng.randint(2, 6)):
        night.join(name)
    for _ in range(150):
        _random_step(night, rng)


# ---------------------------------------------------------------------------
# Fairness: on an ordinary night, nobody waits while someone sings twice
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("seed", range(15))
def test_nobody_is_passed_over_on_an_ordinary_night(night_factory, seed):
    """No model here, just the promises the rotation makes, on a night of
    ordinary buttons (queue from phones, handoff screen, songs play through,
    walk-ups, the odd failed song and skipped turn, and the host starting
    someone's song from the rail):

    - nobody who has a song waiting watches the rotation give someone else two
      songs;
    - a song started out of turn never takes the turn from whoever was up.

    This is the shape of the October bug, where Spencer was passed over lap
    after lap."""
    rng = random.Random(1000 + seed)
    night = night_factory()
    names = rng.sample(NAMES, rng.randint(3, 7))
    for name in names[:-2]:
        night.join(name)
        night.queue_song(name)

    # Since each person last sang: who has sung, while they had a song waiting.
    seen_while_waiting: Dict[int, Set[int]] = {}
    walk_ups = names[-2:]

    for _ in range(120):
        waiting = {p.performer_id for p in night.model.pending.values()} & {
            p.id for p in night.model.circle()
        }
        roll = rng.random()
        if walk_ups and roll < 0.04:
            name = walk_ups.pop()
            night.join(name)
            night.queue_song(name)
            continue
        if roll < 0.35:
            person = rng.choice(night.model.circle())
            night.queue_song(person.name)
            continue

        turn = night.queue["turn"]
        # Someone else's song: the holder's own, in any order, is their turn.
        others = [
            i["id"]
            for i in night.queue["upcoming"]
            if i["performerId"] != turn["performerId"]
        ]
        if others and rng.random() < 0.15:
            # The host's choice, not the rotation's: it counts as the
            # singer's turn, and whoever was up must still be up after it.
            holder = turn["performerId"]
            item = rng.choice(others)
            singer = night.model.pending[item].performer_id
            night.rail_play(item)
            night.song_starts()
            night.song_finishes()
            seen_while_waiting.pop(singer, None)
            if night.queue["turn"]["performerId"] != holder:
                night._fail(
                    f"{night.name_of(singer)}'s song out of turn took the turn "
                    f"from {night.name_of(holder)}"
                )
            continue
        if turn["kind"] == "empty_seat":
            if rng.random() < 0.6:
                night.queue_song(night.up)
            else:
                night.skip_turn()
            continue
        if turn["kind"] != "queued":
            continue

        singer = turn["performerId"]
        night.handoff_play()
        if rng.random() < 0.05:
            # Nobody sang: the same person is up again with their next song.
            night.song_fails()
            continue
        night.song_starts()
        night.song_finishes()

        for person in list(seen_while_waiting):
            if person not in waiting:
                del seen_while_waiting[person]
        for person in waiting - {singer}:
            already = seen_while_waiting.setdefault(person, set())
            if singer in already:
                night._fail(
                    f"{night.name_of(person)} has had a song waiting while "
                    f"{night.name_of(singer)} sang twice"
                )
            already.add(singer)
        seen_while_waiting.pop(singer, None)


# ---------------------------------------------------------------------------
# The rehearsal crowd script still works against the app
# ---------------------------------------------------------------------------


def test_the_fake_crowd_fills_a_room(night_factory):
    """scripts/fake_crowd.py, run against the app with the TV playing whatever
    the handoff screen says. Guards the script against drifting from the API
    before a rehearsal needs it."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "fake_crowd", Path(__file__).parents[2] / "scripts" / "fake_crowd.py"
    )
    assert spec is not None and spec.loader is not None
    fake_crowd = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fake_crowd)

    night = night_factory()
    said: List[str] = []
    crowd = fake_crowd.Crowd(
        night.client, night.code, 5, random.Random(7), out=said.append
    )
    sung = 0
    for _ in range(200):
        crowd.tick()
        turn = night.client.get(night._q(), headers=night.host_headers).json()["turn"]
        if turn["kind"] == "queued":
            response = night.client.post(
                night._q(f"/{turn['itemId']}/play"), headers=night.host_headers
            )
            assert response.status_code == 200, response.text
            sung += 1

    assert len(crowd.bots) == 5
    assert sung > 20
    assert not [line for line in said if line.startswith("!")], said

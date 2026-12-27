"""A crowd of fake phones for a rehearsal: you run the TV, the bots fill the room.

    python scripts/fake_crowd.py ABCD                    # dev, 6 guests
    python scripts/fake_crowd.py ABCD --guests 8 --pace 2
    python scripts/fake_crowd.py ABCD --url https://karaoke.example.com

Open /stage in a real browser and start a session, then point this at its code.
The bots do what phones do, over plain HTTP like a phone: join by code a few at
a time, keep a song or two queued from the songbook, and, when the TV says it's
their turn and they have nothing queued, either pick something or tap "Skip my
turn". You drive the TV: play songs, let them end, press Next, use the rail and
the handoff screen's buttons, and check the TV against the turn this prints.

Every bot's name starts with "Bot", so they're easy to tell apart on the TV and
in the history afterwards. Use it on dev: on prod the bots' songs would land in
the singing history. Ctrl-C stops it; the bots stay on the roster until the
session ends.

Needs only the join code: phones have no account, and neither do the bots.
"""

import argparse
import random
import sys
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional

import httpx

BOT_NAMES = ["Ana", "Ben", "Cat", "Dev", "Eve", "Fin", "Gus", "Hal", "Ivy", "Jo"]


@dataclass
class Bot:
    name: str
    headers: Dict[str, str]
    wants: int  # how many songs this guest likes to keep queued
    idle_turns: int = 0
    queued_titles: List[str] = field(default_factory=list)


class Crowd:
    def __init__(
        self,
        client: httpx.Client,
        code: str,
        guests: int,
        rng: random.Random,
        out=print,
    ) -> None:
        self.client = client
        self.code = code.upper()
        self.rng = rng
        self.out = out
        self.waiting = [f"Bot {n}" for n in rng.sample(BOT_NAMES, guests)]
        self.bots: List[Bot] = []
        self.songs: List[dict] = []
        self.last_turn: Optional[tuple] = None

    # -- phone actions ---------------------------------------------------------

    def join_next(self) -> None:
        name = self.waiting[0]
        response = self.client.post(
            "/api/sessions/join-by-code",
            json={"code": self.code, "display_name": name},
        )
        if response.status_code == 429:
            self.out("  (join rate limit: trying again shortly)")
            return
        if response.status_code != 200:
            raise SystemExit(
                f"Couldn't join {self.code}: {response.status_code} {response.text}"
            )
        self.waiting.pop(0)
        device = response.json()["device_id"]
        bot = Bot(
            name,
            {"X-Session-ID": self.code, "X-Device-ID": device},
            wants=self.rng.choice([1, 1, 2]),
        )
        self.bots.append(bot)
        self.out(f"+ {name} joins")
        if not self.songs:
            self._load_songbook(bot)

    def _load_songbook(self, bot: Bot) -> None:
        response = self.client.get("/api/songs", headers=bot.headers)
        response.raise_for_status()
        self.songs = response.json()
        if not self.songs:
            raise SystemExit("The songbook is empty: nothing for the bots to sing")

    def queue_song(self, bot: Bot) -> None:
        song = self.rng.choice(self.songs)
        response = self.client.post(
            "/api/karaoke-queue",
            headers=bot.headers,
            json={"songId": song["id"], "singer": bot.name},
        )
        if response.status_code == 201:
            self.out(f"  {bot.name} queues {song['title']!r}")
        else:
            self.out(
                f"! {bot.name} couldn't queue: {response.status_code} {response.text}"
            )

    def skip_turn(self, bot: Bot, performer_id: int) -> None:
        response = self.client.post(
            f"/api/sessions/{self.code}/turn/skip",
            headers=bot.headers,
            json={"expected_performer_id": performer_id},
        )
        if response.status_code == 200:
            self.out(f"  {bot.name} taps Skip my turn")
        elif response.status_code == 409:
            self.out(f"  {bot.name} tapped Skip my turn too late (409, fine)")
        else:
            self.out(
                f"! {bot.name} skip failed: {response.status_code} {response.text}"
            )

    # -- one tick of the night -------------------------------------------------

    def queue_state(self) -> Optional[dict]:
        if not self.bots:
            return None
        response = self.client.get("/api/karaoke-queue", headers=self.bots[0].headers)
        if response.status_code in (403, 404, 410):
            raise SystemExit(f"The session is gone ({response.status_code}): stopping")
        response.raise_for_status()
        return response.json()

    def _report_turn(self, state: dict) -> None:
        turn = state["turn"]
        titles = {i["id"]: i["song"]["title"] for i in state["upcoming"]}
        current = state["current"]
        key = (
            turn["kind"],
            turn["performerId"],
            turn["itemId"],
            current and current["id"],
        )
        if key == self.last_turn:
            return
        self.last_turn = key
        now = (
            f"{current['singer']} — {current['song']['title']}"
            if current
            else "nothing"
        )
        if turn["kind"] == "queued":
            up = f"{turn['performerName']} — {titles.get(turn['itemId'], '?')}"
        elif turn["kind"] == "empty_seat":
            up = f"{turn['performerName']} (no song yet)"
        else:
            up = "nobody"
        ribbon = " → ".join(p["name"] for p in turn["circle"])
        self.out(
            f"\n= loaded: {now}\n= TV should say up next: {up}\n= ribbon: {ribbon}"
        )

    def tick(self) -> None:
        if self.waiting and (not self.bots or self.rng.random() < 0.15):
            self.join_next()

        state = self.queue_state()
        if state is None:
            return
        self._report_turn(state)

        queued: Dict[str, int] = {}
        for item in state["upcoming"]:
            queued[item["singer"]] = queued.get(item["singer"], 0) + 1

        turn = state["turn"]
        for bot in self.bots:
            if turn["kind"] == "empty_seat" and turn["performerName"] == bot.name:
                # Up with nothing queued: think for a few ticks, then pick or pass.
                bot.idle_turns += 1
                if bot.idle_turns >= 3:
                    bot.idle_turns = 0
                    if self.rng.random() < 0.6:
                        self.queue_song(bot)
                    else:
                        self.skip_turn(bot, turn["performerId"])
                continue
            bot.idle_turns = 0
            if queued.get(bot.name, 0) < bot.wants and self.rng.random() < 0.2:
                self.queue_song(bot)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="A crowd of fake phones for a rehearsal."
    )
    parser.add_argument("code", help="The session's 4-letter join code")
    parser.add_argument("--url", default="http://localhost:5123", help="API base URL")
    parser.add_argument("--guests", type=int, default=6, help="How many bots (max 10)")
    parser.add_argument(
        "--pace", type=float, default=1.0, help="Seconds between ticks, ×3 (1 = 3 s)"
    )
    parser.add_argument("--seed", type=int, default=None)
    args = parser.parse_args(argv)

    rng = random.Random(args.seed)
    with httpx.Client(base_url=args.url, timeout=20) as client:
        crowd = Crowd(client, args.code, min(args.guests, len(BOT_NAMES)), rng)
        try:
            while True:
                crowd.tick()
                time.sleep(3 * args.pace)
        except KeyboardInterrupt:
            print("\nStopped. The bots stay on the roster until the session ends.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

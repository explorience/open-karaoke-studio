import { FakeSocket } from "./fakeSocket";

import { sessionWebSocketService } from "@/services/sessionWebSocketService";
import {
  selectCurrentSongId,
  useKaraokePlayerStore,
} from "@/stores/useKaraokePlayerStore";

const player = () => useKaraokePlayerStore.getState();
let socket: FakeSocket;

beforeEach(() => {
  jest.useFakeTimers();
  sessionWebSocketService.connectToSession("session-1", "dev-1");
  socket = FakeSocket.to("/ws/session/session-1");
  player().connect();
  socket.open();
  socket.sent = [];
});

afterEach(() => {
  player().disconnect();
  sessionWebSocketService.disconnect();
  jest.useRealTimers();
});

it("learns what's playing on joining mid-song", () => {
  socket.receive({
    type: "session_connected",
    session_id: "session-1",
    performance_state: {
      current_song_id: "song-1",
      vocal_volume: 0.3,
      is_playing: true,
      duration: 200,
    },
  });
  expect(selectCurrentSongId(player())).toBe("song-1");
  expect(player()).toMatchObject({
    connected: true,
    vocalVolume: 0.3,
    isPlaying: true,
    duration: 200,
  });
});

it("sends a change under the server's name for it", () => {
  player().setBackingVocalVolume(0.5);
  player().setLyricsOffset(-500);
  expect(player()).toMatchObject({
    backingVocalVolume: 0.5,
    lyricsOffset: -500,
  });
  expect(socket.sent).toEqual([
    {
      type: "update_performance_control",
      control: "backing_vocal_volume",
      value: 0.5,
    },
    {
      type: "update_performance_control",
      control: "lyrics_offset",
      value: -500,
    },
  ]);
});

it("doesn't let an older broadcast pull a fader back", () => {
  player().setVocalVolume(0.8);
  const stale = { type: "performance_state", state: { vocal_volume: 0 } };
  socket.receive(stale);
  expect(player().vocalVolume).toBe(0.8);

  jest.advanceTimersByTime(1500);
  socket.receive(stale);
  expect(player().vocalVolume).toBe(0);
});

it("takes a new song's mix, whatever was just moved", () => {
  player().setVocalVolume(0.8);
  socket.receive({
    type: "song_loaded",
    state: { current_song_id: "song-2", vocal_volume: 0 },
  });
  expect(player()).toMatchObject({ sessionSongId: "song-2", vocalVolume: 0 });
});

it("follows a change made on the TV", () => {
  socket.receive({
    type: "control_updated",
    control: "lyrics_size",
    value: "large",
  });
  expect(player().lyricsSize).toBe("large");
});

it("never asks to move the song: only the host may", () => {
  player().seek(30);
  expect(socket.sent).toEqual([]);
});

it("keeps nothing from one session for the next", () => {
  socket.receive({
    type: "performance_state",
    state: { current_song_id: "song-1", vocal_volume: 0.4 },
  });
  player().disconnect();
  expect(player()).toMatchObject({ sessionSongId: null, vocalVolume: 0 });
});

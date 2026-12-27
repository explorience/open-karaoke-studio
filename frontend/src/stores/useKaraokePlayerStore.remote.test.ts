/** What a device does when the host controls playback from another one. */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { sessionWebSocketService } from "../services/sessionWebSocketService";
import { useKaraokePlayerStore } from "./useKaraokePlayerStore";
import { usePlaybackStateStore } from "./usePlaybackStateStore";

const listeners = vi.hoisted(() => new Map<string, () => void>());

vi.mock("../services/sessionWebSocketService", () => ({
  sessionWebSocketService: {
    on: vi.fn((event: string, listener: () => void) => {
      listeners.set(event, listener);
      return () => listeners.delete(event);
    }),
    isConnectionActive: vi.fn(() => false),
    updatePerformanceControl: vi.fn(),
    updatePlayerState: vi.fn(),
    playback: vi.fn(),
    pause: vi.fn(),
  },
}));

const play = vi.fn();
const pause = vi.fn();
const seek = vi.fn();

describe("playback controlled from another device", () => {
  beforeEach(() => {
    usePlaybackStateStore.setState({
      songId: null,
      isReady: false,
      isPlaying: false,
      songEnded: false,
      play,
      pause,
      seek,
    });
    useKaraokePlayerStore.getState().connect();
    vi.clearAllMocks();
  });

  it("only shows it on a device without the song", () => {
    listeners.get("playback_play")!();
    expect(useKaraokePlayerStore.getState().isPlaying).toBe(true);
    listeners.get("playback_pause")!();
    expect(useKaraokePlayerStore.getState().isPlaying).toBe(false);
    listeners.get("playback_restart")!();
    expect(play).not.toHaveBeenCalled();
    expect(pause).not.toHaveBeenCalled();
    expect(sessionWebSocketService.updatePlayerState).not.toHaveBeenCalled();
  });

  it("plays, pauses and starts over on the stage", () => {
    usePlaybackStateStore.setState({ songId: "a", isReady: true });
    listeners.get("playback_play")!();
    expect(play).toHaveBeenCalledTimes(1);
    listeners.get("playback_pause")!();
    expect(pause).toHaveBeenCalledTimes(1);
    listeners.get("playback_restart")!();
    expect(seek).toHaveBeenCalledWith(0, expect.anything());
    expect(sessionWebSocketService.playback).toHaveBeenCalled();
  });

  it("tells the session when the song runs out", () => {
    usePlaybackStateStore.setState({ songId: "a", duration: 90 });
    usePlaybackStateStore.setState({ songEnded: true });
    expect(sessionWebSocketService.updatePlayerState).toHaveBeenCalledWith({
      isPlaying: false,
      currentTime: 90,
      duration: undefined,
    });
  });

  it("lets go of a song taken off the queue", async () => {
    usePlaybackStateStore.setState({ songId: "a", isReady: true });
    await useKaraokePlayerStore.getState().unloadSong();
    expect(useKaraokePlayerStore.getState().songId).toBeNull();
    expect(usePlaybackStateStore.getState().isReady).toBe(false);
  });
});

import { beforeEach, describe, expect, it, vi } from "vitest";
import { sessionWebSocketService } from "@/services/sessionWebSocketService";
import type { SessionServerMessage } from "@/types/api.gen";
import { useKaraokePlayerStore } from "./useKaraokePlayerStore";
import { usePlaybackStateStore } from "./usePlaybackStateStore";
import { useSessionStore } from "./sessionStore";
import { useSongCountdownStore } from "./useSongCountdownStore";
import { useStageRoleStore } from "./useStageRoleStore";

/** What the server's message does, without a socket. */
const receive = (message: SessionServerMessage) =>
  (
    sessionWebSocketService as unknown as {
      emit: (data: SessionServerMessage) => void;
    }
  ).emit(message);

const tellRole = (role: "active" | "standby") =>
  receive({ type: "stage_role", role, stage_connected: true });

describe("useStageRoleStore", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    useStageRoleStore.setState({ role: "asking", stageConnected: false });
    usePlaybackStateStore.getState().clearSong();
  });

  it("drops the song and the countdown when the stage moves away", () => {
    const report = vi.spyOn(sessionWebSocketService, "updatePlayerState");
    tellRole("active");
    useKaraokePlayerStore.getState().setSongId("song-1", 200);
    usePlaybackStateStore.setState({ isPlaying: true });
    useSongCountdownStore.getState().request("song-2");

    tellRole("standby");

    expect(useStageRoleStore.getState().role).toBe("standby");
    expect(usePlaybackStateStore.getState().songId).toBeNull();
    expect(useKaraokePlayerStore.getState().isPlaying).toBe(false);
    expect(useSongCountdownStore.getState().countdown.phase).toBe("idle");
    // The song is the other screen's now; this one has nothing to report.
    expect(report).not.toHaveBeenCalled();
  });

  it("keeps the song when told again that it is the stage", () => {
    useKaraokePlayerStore.getState().setSongId("song-1", 200);
    tellRole("active");
    expect(usePlaybackStateStore.getState().songId).toBe("song-1");
  });

  it("stays the stage when the page is left with a song loaded", () => {
    const release = vi.spyOn(sessionWebSocketService, "releaseStage");
    tellRole("active");
    useKaraokePlayerStore.getState().setSongId("song-1", 200);
    useStageRoleStore.getState().leave();
    expect(release).not.toHaveBeenCalled();

    usePlaybackStateStore.getState().clearSong();
    useStageRoleStore.getState().leave();
    expect(release).toHaveBeenCalled();
  });

  it("asks again in the next session", () => {
    useSessionStore.setState({ sessionId: "AAAA" });
    tellRole("active");
    useSessionStore.setState({ sessionId: null });
    expect(useStageRoleStore.getState().role).toBe("asking");
  });

  it("stops asking when the socket is turned away, but a running stage keeps going", () => {
    const turnedAway = () =>
      receive({ type: "auth_failed", reason: "not_a_member" });
    tellRole("active");
    turnedAway();
    expect(useStageRoleStore.getState().role).toBe("active");

    useStageRoleStore.setState({ role: "asking" });
    turnedAway();
    expect(useStageRoleStore.getState().role).toBe("refused");
  });

  it("says so when this browser isn't the host", () => {
    receive({
      type: "permission_denied",
      action: "claim_stage",
      reason: "Host-only action",
    });
    expect(useStageRoleStore.getState().role).toBe("refused");
  });
});

/**
 * The Live page's connection to the host's running session.
 *
 * It has its own socket, signed in as a remote control, and keeps the session's
 * state here instead of in the player stores: those are for the devices in the
 * session, and the one that plays the song listens to them. Nothing here can
 * load or play audio.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useApiQuery } from "@/hooks/api/useApi";
import { useInvalidateSongLyrics } from "@/hooks/api/useLyricsOptions";
import SessionWebSocketService from "@/services/sessionWebSocketService";
import { useConnectionStore } from "@/stores/connectionStore";
import {
  shouldIgnoreWebSocketUpdate,
  trackLocalUpdate,
} from "@/stores/shared/websocketSync";
import type {
  LocalUpdateTracker,
  PerformanceState,
} from "@/stores/shared/types";
import type { SessionResponse } from "@/types/api.gen";

type HostSession = SessionResponse;

const SESSION_KEY = ["live-session"] as const;
// How soon the page notices a session that started, or replaced this one.
const NO_SESSION_POLL_MS = 5000;
const SESSION_POLL_MS = 20000;

/** The signed-in host's running session; null when there is none. */
export function useHostSession() {
  return useApiQuery<HostSession | null, typeof SESSION_KEY>(
    SESSION_KEY,
    "sessions/my",
    {
      refetchInterval: (query) =>
        query.state.data ? SESSION_POLL_MS : NO_SESSION_POLL_MS,
      refetchOnMount: "always",
    },
  );
}

export type LiveLevel =
  | "vocal_volume"
  | "backing_vocal_volume"
  | "instrumental_volume";

const INITIAL_STATE: PerformanceState = {
  vocal_volume: 0,
  backing_vocal_volume: 1,
  instrumental_volume: 1,
  headphones_volume: null,
  lyrics_size: "medium",
  lyrics_offset: 0,
  current_time: 0,
  duration: 0,
  is_playing: false,
  current_song_id: null,
  is_ready: false,
};

export function useLiveConnection(sessionId: string) {
  const queryClient = useQueryClient();
  const invalidateLyrics = useInvalidateSongLyrics();
  const [state, setState] = useState(INITIAL_STATE);
  const [greeted, setGreeted] = useState(false);
  const socketDown = useConnectionStore((s) => s.sessionSocketDown);
  const [socket] = useState(() => new SessionWebSocketService());
  const localUpdates = useRef<LocalUpdateTracker>({});

  useEffect(() => {
    /** What another device says, apart from what was just changed here. */
    const merge = (update: Partial<PerformanceState>) =>
      setState((previous) => ({
        ...previous,
        ...Object.fromEntries(
          Object.entries(update).filter(
            ([control, value]) =>
              !shouldIgnoreWebSocketUpdate(
                localUpdates.current,
                control,
                value,
              ),
          ),
        ),
      }));
    const refetchSession = () =>
      void queryClient.invalidateQueries({ queryKey: SESSION_KEY });

    const cleanups = [
      socket.on("session_connected", (data) => {
        localUpdates.current = {};
        merge(data.performance_state);
        setGreeted(true);
        socket.requestQueueUpdate();
      }),
      socket.on("performance_state", (data) => merge(data.state)),
      socket.on("song_loaded", (data) => merge(data.state)),
      socket.on("song_ready", (data) => merge(data.state)),
      socket.on("control_updated", (data) =>
        merge({ [data.control]: data.value }),
      ),
      socket.on("playback_play", () => merge({ is_playing: true })),
      socket.on("playback_pause", () => merge({ is_playing: false })),
      socket.on("playback_restart", () =>
        merge({ is_playing: true, current_time: 0 }),
      ),
      socket.on("queue_updated", (data) =>
        // The same payload GET /api/karaoke-queue returns.
        queryClient.setQueryData(["karaoke-queue", sessionId], data),
      ),
      socket.on("lyrics_changed", (data) => invalidateLyrics(data.song_id)),
      socket.on("session_ended", () => {
        socket.disconnect();
        refetchSession();
      }),
      socket.on("auth_failed", refetchSession),
    ];
    socket.connectAsRemote(sessionId);
    return () => {
      cleanups.forEach((cleanup) => cleanup());
      socket.disconnect();
      setGreeted(false);
    };
  }, [socket, sessionId, queryClient, invalidateLyrics]);

  /** Show a change made here at once: the server sends it to everyone else. */
  const setLocally = useCallback((update: Partial<PerformanceState>) => {
    for (const [control, value] of Object.entries(update)) {
      trackLocalUpdate(localUpdates.current, control, value);
    }
    setState((previous) => ({ ...previous, ...update }));
  }, []);

  const controls = useMemo(
    () => ({
      play: () => {
        setLocally({ is_playing: true });
        socket.playback();
      },
      pause: () => {
        setLocally({ is_playing: false });
        socket.pause();
      },
      restart: () => {
        setLocally({ is_playing: true, current_time: 0 });
        socket.restart();
      },
      setLevel: (control: LiveLevel, value: number) => {
        setLocally({ [control]: value });
        socket.updatePerformanceControl(control, value);
      },
      setLyricsOffset: (value: number) => {
        setLocally({ lyrics_offset: value });
        socket.updatePerformanceControl("lyrics_offset", value);
      },
    }),
    [socket, setLocally],
  );

  return { state, connected: greeted && !socketDown, controls };
}

export type LiveControls = ReturnType<typeof useLiveConnection>["controls"];

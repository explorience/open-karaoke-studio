import { create } from "zustand";

import { sessionWebSocketService } from "@/services/sessionWebSocketService";
import type {
  ControlValue,
  LocalUpdateTracker,
  PerformanceControlName,
  PerformanceState,
} from "@/stores/shared/types";
import {
  clearLocalUpdates,
  shouldIgnoreWebSocketUpdate,
  toSnakeCase,
  trackLocalUpdate,
} from "@/stores/shared/websocketSync";

/**
 * The remote-control half of the web app's player store, under the same names
 * so the shared hooks work with it. This phone never plays the song: it shows
 * what the stage reports and sends the mix and lyrics changes a guest makes.
 *
 * Holds one session's state: `connect` listens to the current session's socket
 * and `disconnect` puts everything back to the defaults.
 */
interface KaraokePlayerState {
  /** Always null here: no audio is loaded on a phone. */
  songId: string | null;
  /** The song on stage, as the server reports it. */
  sessionSongId: string | null;
  isPlaying: boolean;
  isReady: boolean;
  currentTime: number;
  duration: number;

  vocalVolume: number;
  backingVocalVolume: number;
  instrumentalVolume: number;
  headphonesVolume: number;
  /** The stage has a working headphones output for the singer. */
  headphonesAvailable: boolean;
  lyricsSize: "small" | "medium" | "large";
  /** Milliseconds. Positive shows the lyrics earlier. */
  lyricsOffset: number;

  connected: boolean;

  connect: () => void;
  disconnect: () => void;
  setVocalVolume: (volume: number) => void;
  setBackingVocalVolume: (volume: number) => void;
  setInstrumentalVolume: (volume: number) => void;
  setHeadphonesVolume: (volume: number) => void;
  setLyricsSize: (size: "small" | "medium" | "large") => void;
  setLyricsOffset: (offset: number) => void;
  /** Does nothing: the server takes playback commands from the host only. */
  seek: (time: number) => void;
}

const DEFAULTS = {
  songId: null,
  sessionSongId: null,
  isPlaying: false,
  isReady: false,
  currentTime: 0,
  duration: 0,
  vocalVolume: 0,
  backingVocalVolume: 1,
  instrumentalVolume: 1,
  headphonesVolume: 1,
  headphonesAvailable: false,
  lyricsSize: "medium",
  lyricsOffset: 0,
  connected: false,
} satisfies Partial<KaraokePlayerState>;

type Control =
  | "vocalVolume"
  | "backingVocalVolume"
  | "instrumentalVolume"
  | "headphonesVolume"
  | "lyricsSize"
  | "lyricsOffset";

export const useKaraokePlayerStore = create<KaraokePlayerState>((set) => {
  // What this phone changed in the last second, so the stage's broadcasts
  // from just before don't pull a fader back while it's being moved.
  const lastLocalUpdate: LocalUpdateTracker = {};
  let cleanups: (() => void)[] = [];

  const change = (control: Control, value: ControlValue) => {
    const name = toSnakeCase(control) as PerformanceControlName;
    trackLocalUpdate(lastLocalUpdate, name, value);
    set({ [control]: value } as Partial<KaraokePlayerState>);
    sessionWebSocketService.updatePerformanceControl(name, value);
  };

  const receive = (data: Partial<PerformanceState>) => {
    const next: Partial<KaraokePlayerState> = {};
    const isNews = (name: keyof PerformanceState) =>
      data[name] !== undefined &&
      !shouldIgnoreWebSocketUpdate(lastLocalUpdate, name, data[name]);

    if (data.current_song_id !== undefined) {
      next.sessionSongId = data.current_song_id;
    }
    if (isNews("vocal_volume")) next.vocalVolume = data.vocal_volume;
    if (isNews("backing_vocal_volume")) {
      next.backingVocalVolume = data.backing_vocal_volume;
    }
    if (isNews("instrumental_volume")) {
      next.instrumentalVolume = data.instrumental_volume;
    }
    if (data.headphones_volume !== undefined) {
      next.headphonesAvailable = data.headphones_volume !== null;
      if (data.headphones_volume !== null && isNews("headphones_volume")) {
        next.headphonesVolume = data.headphones_volume;
      }
    }
    if (isNews("lyrics_size")) next.lyricsSize = data.lyrics_size;
    if (isNews("lyrics_offset")) next.lyricsOffset = data.lyrics_offset;
    if (data.is_playing !== undefined) next.isPlaying = data.is_playing;
    if (data.is_ready !== undefined) next.isReady = data.is_ready;
    if (data.current_time !== undefined) next.currentTime = data.current_time;
    if (data.duration !== undefined) next.duration = data.duration;
    set(next);
  };

  const receiveState = (data: { state?: Partial<PerformanceState> }) => {
    if (data?.state) receive(data.state);
  };

  // A new song brings its own mix, so nothing changed for the last one counts.
  const receiveNewSong = (data: { state?: Partial<PerformanceState> }) => {
    clearLocalUpdates(lastLocalUpdate);
    receiveState(data);
  };

  return {
    ...DEFAULTS,

    connect: () => {
      cleanups.forEach((cleanup) => cleanup());
      cleanups = [
        sessionWebSocketService.on("performance_state", receiveState),
        sessionWebSocketService.on("song_loaded", receiveNewSong),
        sessionWebSocketService.on("song_ready", receiveState),
        sessionWebSocketService.on("control_updated", ({ control, value }) =>
          receive({ [control]: value } as Partial<PerformanceState>),
        ),
        sessionWebSocketService.on("playback_play", () =>
          set({ isPlaying: true }),
        ),
        sessionWebSocketService.on("playback_pause", () =>
          set({ isPlaying: false }),
        ),
        sessionWebSocketService.on("session_connected", (data) => {
          set({ connected: true });
          if (data.performance_state) receive(data.performance_state);
        }),
      ];
      set({ connected: sessionWebSocketService.isConnectionActive() });
    },

    disconnect: () => {
      cleanups.forEach((cleanup) => cleanup());
      cleanups = [];
      clearLocalUpdates(lastLocalUpdate);
      set(DEFAULTS);
    },

    setVocalVolume: (volume) => change("vocalVolume", volume),
    setBackingVocalVolume: (volume) => change("backingVocalVolume", volume),
    setInstrumentalVolume: (volume) => change("instrumentalVolume", volume),
    setHeadphonesVolume: (volume) => change("headphonesVolume", volume),
    setLyricsSize: (size) => change("lyricsSize", size),
    setLyricsOffset: (offset) => change("lyricsOffset", offset),
    seek: () => {},
  };
});

/** The song on stage. Named as in the web app, where the stage has its own. */
export const selectCurrentSongId = (state: KaraokePlayerState) =>
  state.songId || state.sessionSongId;

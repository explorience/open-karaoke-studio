/**
 * Karaoke Player Store - Facade Integration Layer
 *
 * This is a facade that integrates three focused stores:
 * - useAudioControlsStore: Volume controls
 * - usePlaybackStateStore: Playback timing and Web Audio API
 * - useUIPreferencesStore: Display preferences and mini-player
 *
 * It provides a unified API for components (backward-compatible)
 * and handles WebSocket synchronization across all sub-stores.
 */

import { create } from "zustand";
import { sessionWebSocketService } from "../services/sessionWebSocketService";
import { createLogger } from "@/lib/logger";
import { useAudioControlsStore } from "./useAudioControlsStore";
import { usePlaybackStateStore } from "./usePlaybackStateStore";
import { useUIPreferencesStore } from "./useUIPreferencesStore";
import { useSettingsStore } from "./useSettingsStore";
import {
  PerformanceState,
  MiniPlayerPosition,
  LocalUpdateTracker,
  ControlValue,
  PerformanceControlName,
} from "./shared/types";
import {
  shouldIgnoreWebSocketUpdate as shouldIgnore,
  trackLocalUpdate,
  clearLocalUpdates,
} from "./shared/websocketSync";

const logger = createLogger("store:player");

/**
 * How long a playing song takes to fade out when another song replaces it.
 * A guess, to be tuned on the TV.
 */
export const SONG_CHANGE_FADE_MS = 3000;

// Extend window interface for cleanup storage
declare global {
  interface Window {
    __playerWebSocketCleanup?: (() => void)[];
  }
}

interface KaraokePlayerState {
  // Audio/track info (from playbackState)
  songId: string | null;
  instrumentalUrl: string;
  vocalUrl: string;
  backingVocalUrl: string;
  isReady: boolean;
  isLoading: boolean;
  duration: number;
  error: string | null;

  // The session's current song as the server reports it. A device that only
  // controls the stage (the performer's phone) never loads audio, so songId
  // stays null there; read selectCurrentSongId rather than either field.
  sessionSongId: string | null;

  // Song metadata for display (from uiPreferences)
  songTitle: string | null;
  songArtist: string | null;

  // Playback state (from playbackState)
  isPlaying: boolean;
  currentTime: number;
  songEnded: boolean;

  // Controls (from audioControls)
  vocalVolume: number;
  backingVocalVolume: number;
  instrumentalVolume: number;
  headphonesVolume: number;
  /**
   * The stage has a working headphones output for the singer. Learned from
   * the session, so it is right on phones as well as on the stage.
   */
  headphonesAvailable: boolean;

  // UI preferences (from uiPreferences)
  lyricsSize: "small" | "medium" | "large";
  lyricsOffset: number;
  autoScrollEnabled: boolean;

  // Connection state
  connected: boolean;

  // Mini-player state (from uiPreferences)
  miniPlayerEnabled: boolean;
  miniPlayerPosition: MiniPlayerPosition;
  miniPlayerDismissed: boolean;

  // Actions
  connect: () => void;
  disconnect: () => void;
  setSongId: (id: string, duration?: number, gainDb?: number | null) => void;
  setSongAndLoad: (
    id: string,
    duration?: number,
    title?: string,
    artist?: string,
    gainDb?: number | null,
  ) => Promise<void>;
  /** The stage's song was taken off the queue: fade it out and let go of it. */
  unloadSong: () => Promise<void>;
  /**
   * The stage moved to another screen: go quiet at once and let go of the
   * song. Reports nothing, because the song is the other screen's now.
   */
  dropSong: () => void;
  load: () => Promise<void>;
  play: () => void;
  pause: () => void;
  userPlay: () => void;
  userPause: () => void;
  seek: (time: number) => void;
  resetSongEnded: () => void;
  setVocalVolume: (volume: number) => void;
  setBackingVocalVolume: (volume: number) => void;
  setInstrumentalVolume: (volume: number) => void;
  setHeadphonesVolume: (volume: number) => void;
  setLyricsSize: (size: "small" | "medium" | "large") => void;
  setLyricsOffset: (offset: number) => void;
  setAutoScrollEnabled: (enabled: boolean) => void;
  cleanup: () => void;
  getWaveformData: () => number[] | null;
  getFrequencyData: () => number[] | null;
  setMiniPlayerEnabled: (enabled: boolean) => void;
  setMiniPlayerPosition: (position: MiniPlayerPosition) => void;
  dismissMiniPlayer: () => void;
  updateFromWebSocket: (data: Partial<PerformanceState>) => void;
}

export const useKaraokePlayerStore = create<KaraokePlayerState>((set, get) => {
  // Track local updates to prevent WebSocket echoes
  const lastLocalUpdate: LocalUpdateTracker = {};

  // Flag to prevent WebSocket interference during song loading
  let isLoadingNewSong: boolean = false;
  // The song setSongAndLoad is currently fading towards, so a repeat call for
  // it (the player's load effect re-running mid-fade) doesn't load it twice.
  let switchingTo: string | null = null;

  function updatePerformanceControl(
    control: PerformanceControlName,
    value: ControlValue,
  ) {
    trackLocalUpdate(lastLocalUpdate, control, value);
    logger.debug("Sending performance control update:", control, "=", value);
    sessionWebSocketService.updatePerformanceControl(control, value);
  }

  // The stage owns the mix it is playing. Push it whenever the server's copy may
  // differ: after a song load resets it, and after reconnecting (an API restart
  // forgets it). Otherwise phones show the server's stale values.
  function pushMixToSession() {
    const { vocalVolume, backingVocalVolume, instrumentalVolume } =
      useAudioControlsStore.getState();
    updatePerformanceControl("vocal_volume", vocalVolume);
    updatePerformanceControl("backing_vocal_volume", backingVocalVolume);
    updatePerformanceControl("instrumental_volume", instrumentalVolume);
    pushHeadphonesToSession();
    updatePerformanceControl(
      "lyrics_offset",
      useUIPreferencesStore.getState().lyricsOffset,
    );
  }

  /** The headphones level, or null when this stage has no headphones. */
  function pushHeadphonesToSession() {
    const available = usePlaybackStateStore.getState().headphonesReady;
    set({ headphonesAvailable: available });
    updatePerformanceControl(
      "headphones_volume",
      available ? useAudioControlsStore.getState().headphonesVolume : null,
    );
  }

  function updatePlayerState(
    updates: Partial<
      Pick<KaraokePlayerState, "isPlaying" | "currentTime" | "duration">
    >,
  ) {
    if (updates.currentTime !== undefined) {
      trackLocalUpdate(lastLocalUpdate, "current_time", updates.currentTime);
    }
    sessionWebSocketService.updatePlayerState(updates);
  }

  // Subscribe to child store changes
  useAudioControlsStore.subscribe((state) => {
    set({
      vocalVolume: state.vocalVolume,
      backingVocalVolume: state.backingVocalVolume,
      instrumentalVolume: state.instrumentalVolume,
      headphonesVolume: state.headphonesVolume,
    });
  });

  usePlaybackStateStore.subscribe((state, previous) => {
    // Only the device playing songs opens a headphones output, so only the
    // stage ever gets here.
    if (state.headphonesReady !== previous.headphonesReady) {
      pushHeadphonesToSession();
    }
    // The song ran out. Nothing else says so, and the other devices would go
    // on showing it as playing.
    if (state.songEnded && !previous.songEnded) {
      updatePlayerState({ currentTime: state.duration, isPlaying: false });
    }
    set({
      songId: state.songId,
      instrumentalUrl: state.instrumentalUrl,
      vocalUrl: state.vocalUrl,
      backingVocalUrl: state.backingVocalUrl,
      isReady: state.isReady,
      isLoading: state.isLoading,
      duration: state.duration,
      error: state.error,
      isPlaying: state.isPlaying,
      currentTime: state.currentTime,
      songEnded: state.songEnded,
    });
  });

  useUIPreferencesStore.subscribe((state) => {
    set({
      lyricsSize: state.lyricsSize,
      lyricsOffset: state.lyricsOffset,
      autoScrollEnabled: state.autoScrollEnabled,
      songTitle: state.songTitle,
      songArtist: state.songArtist,
      miniPlayerEnabled: state.miniPlayerEnabled,
      miniPlayerPosition: state.miniPlayerPosition,
      miniPlayerDismissed: state.miniPlayerDismissed,
    });
  });

  return {
    // Initial state - aggregated from child stores
    songId: null,
    instrumentalUrl: "",
    vocalUrl: "",
    backingVocalUrl: "",
    isReady: false,
    isLoading: false,
    duration: 0,
    error: null,
    sessionSongId: null,
    songTitle: null,
    songArtist: null,
    isPlaying: false,
    currentTime: 0,
    songEnded: false,
    vocalVolume: 0,
    backingVocalVolume: 1.0,
    instrumentalVolume: 1.0,
    headphonesVolume: 1.0,
    headphonesAvailable: false,
    lyricsSize: "medium",
    lyricsOffset: 0,
    autoScrollEnabled: true,
    connected: false,
    miniPlayerEnabled: true,
    miniPlayerPosition: { x: 24, y: 24 },
    miniPlayerDismissed: false,

    connect: () => {
      logger.debug("[KaraokePlayerStore] Setting up WebSocket listeners");

      const cleanupPerformanceState = sessionWebSocketService.on(
        "performance_state",
        ({ state }) => get().updateFromWebSocket(state),
      );

      // The stage announces each song it loads; the server forwards that to
      // every other device in the session.
      const handleSongAnnounced = ({ state }: { state: PerformanceState }) =>
        set({ sessionSongId: state.current_song_id });
      const cleanupSongLoaded = sessionWebSocketService.on(
        "song_loaded",
        handleSongAnnounced,
      );
      const cleanupSongReady = sessionWebSocketService.on(
        "song_ready",
        handleSongAnnounced,
      );

      const cleanupControlUpdated = sessionWebSocketService.on(
        "control_updated",
        ({ control, value }) => get().updateFromWebSocket({ [control]: value }),
      );

      const cleanupPlaybackPlay = sessionWebSocketService.on(
        "playback_play",
        () => {
          // Only the device with the song loaded plays it. The others (the
          // host signed in elsewhere) just show it, and report nothing.
          if (!usePlaybackStateStore.getState().songId) {
            set({ isPlaying: true });
          } else if (usePlaybackStateStore.getState().isReady) {
            get().play();
          }
        },
      );

      const cleanupPlaybackPause = sessionWebSocketService.on(
        "playback_pause",
        () => {
          if (!usePlaybackStateStore.getState().songId) {
            set({ isPlaying: false });
          } else {
            get().pause();
          }
        },
      );

      const cleanupPlaybackRestart = sessionWebSocketService.on(
        "playback_restart",
        () => {
          if (!usePlaybackStateStore.getState().isReady) return;
          get().seek(0);
          if (!usePlaybackStateStore.getState().isPlaying) get().userPlay();
        },
      );

      const cleanupSessionConnected = sessionWebSocketService.on(
        "session_connected",
        (data) => {
          logger.debug(
            "[KaraokePlayerStore] Received session_connected event",
            data,
          );
          // A phone opened mid-song learns the song here, not from song_loaded.
          set({
            connected: true,
            sessionSongId: data.performance_state.current_song_id,
          });
          if (data.is_session_owner && get().songId) {
            pushMixToSession();
          }
        },
      );

      const cleanupSessionEnded = sessionWebSocketService.on(
        "session_ended",
        (data) => {
          logger.debug("[KaraokePlayerStore] Session ended:", data);
          set({ connected: false });
        },
      );

      window.__playerWebSocketCleanup = [
        cleanupPerformanceState,
        cleanupSongLoaded,
        cleanupSongReady,
        cleanupControlUpdated,
        cleanupPlaybackPlay,
        cleanupPlaybackPause,
        cleanupPlaybackRestart,
        cleanupSessionConnected,
        cleanupSessionEnded,
      ];

      if (sessionWebSocketService.isConnectionActive()) {
        logger.debug("[KaraokePlayerStore] WebSocket already connected");
        set({ connected: true });
      }
    },

    disconnect: () => {
      if (window.__playerWebSocketCleanup) {
        window.__playerWebSocketCleanup.forEach((cleanup: () => void) =>
          cleanup(),
        );
        delete window.__playerWebSocketCleanup;
      }
      set({ connected: false });
    },

    setSongId: (id: string, duration?: number, gainDb?: number | null) => {
      usePlaybackStateStore.getState().setSongId(id, duration, gainDb);
      useUIPreferencesStore.getState().resetMiniPlayerDismissed();
    },

    setSongAndLoad: async (
      id: string,
      duration?: number,
      title?: string,
      artist?: string,
      gainDb?: number | null,
    ) => {
      if (id === switchingTo) return;
      switchingTo = id;
      isLoadingNewSong = true;

      // Within a night, one song never cuts another off: whatever is playing
      // fades out first. Nobody asks for this and nothing shows it. It is
      // simply how songs change over. Pausing stays instant, and so does
      // leaving the session, which cleans up without coming through here.
      //
      // Carried on even if a pause interrupts the fade: the queue has
      // already moved on to this song.
      await usePlaybackStateStore.getState().fadeOut(SONG_CHANGE_FADE_MS);
      if (switchingTo !== id) return; // a later song overtook this one
      switchingTo = null;

      get().cleanup();
      get().setSongId(id, duration, gainDb);
      useUIPreferencesStore
        .getState()
        .setSongMetadata(title || null, artist || null);
      usePlaybackStateStore.getState().resetSongEnded();
      useAudioControlsStore.getState().resetAudioControls();
      useUIPreferencesStore.getState().resetLyricsOffset();
      pushMixToSession();

      sessionWebSocketService.songLoaded(id, duration || 0);

      await get().load();

      setTimeout(() => {
        isLoadingNewSong = false;
        clearLocalUpdates(lastLocalUpdate);
        logger.debug("Re-enabled WebSocket performance state updates");
      }, 500);
    },

    unloadSong: async () => {
      const id = get().songId;
      if (!id) return;
      await usePlaybackStateStore.getState().fadeOut(SONG_CHANGE_FADE_MS);
      // Another song took over during the fade.
      if (switchingTo !== null || get().songId !== id) return;
      get().cleanup();
      usePlaybackStateStore.getState().clearSong();
      updatePlayerState({ currentTime: 0, isPlaying: false });
    },

    dropSong: () => {
      switchingTo = null; // a song still fading in here never loads
      isLoadingNewSong = false;
      get().cleanup();
      usePlaybackStateStore.getState().clearSong();
    },

    load: async () => {
      await usePlaybackStateStore.getState().load();
      const { duration, isReady } = usePlaybackStateStore.getState();
      if (!isReady) {
        // The server gives the turn back: nobody can sing a song that won't load.
        sessionWebSocketService.songFailed(get().songId ?? "");
        return;
      }
      sessionWebSocketService.songReady(get().songId ?? "", duration || 0);
    },

    play: () => {
      const audioControls = useAudioControlsStore.getState();
      const playbackState = usePlaybackStateStore.getState();

      playbackState.play({
        vocal: audioControls.vocalVolume,
        backing: audioControls.backingVocalVolume,
        instrumental: audioControls.instrumentalVolume,
      });

      playbackState.startTimeUpdate((state) => {
        updatePlayerState(state);
      });

      updatePlayerState({ isPlaying: true });
    },

    pause: () => {
      const playbackState = usePlaybackStateStore.getState();

      playbackState.pause();
      playbackState.stopTimeUpdate();
      updatePlayerState({
        currentTime: playbackState.currentTime,
        isPlaying: false,
      });
    },

    userPlay: () => {
      sessionWebSocketService.playback();
      get().play();
    },

    userPause: () => {
      sessionWebSocketService.pause();
      get().pause();
    },

    seek: (timeSeconds: number) => {
      const audioControls = useAudioControlsStore.getState();
      const playbackState = usePlaybackStateStore.getState();

      playbackState.seek(timeSeconds, {
        vocal: audioControls.vocalVolume,
        backing: audioControls.backingVocalVolume,
        instrumental: audioControls.instrumentalVolume,
      });

      if (playbackState.isPlaying) {
        playbackState.startTimeUpdate((state) => {
          updatePlayerState(state);
        });
      }

      updatePlayerState({ currentTime: timeSeconds });
    },

    resetSongEnded: () => {
      usePlaybackStateStore.getState().resetSongEnded();
    },

    setVocalVolume: (volume: number) => {
      useAudioControlsStore.getState().setVocalVolume(volume);
      updatePerformanceControl("vocal_volume", volume);
    },

    setBackingVocalVolume: (volume: number) => {
      useAudioControlsStore.getState().setBackingVocalVolume(volume);
      updatePerformanceControl("backing_vocal_volume", volume);
    },

    setInstrumentalVolume: (volume: number) => {
      useAudioControlsStore.getState().setInstrumentalVolume(volume);
      updatePerformanceControl("instrumental_volume", volume);
    },

    setHeadphonesVolume: (volume: number) => {
      useAudioControlsStore.getState().setHeadphonesVolume(volume);
      updatePerformanceControl("headphones_volume", volume);
    },

    setLyricsSize: (size: "small" | "medium" | "large") => {
      useUIPreferencesStore.getState().setLyricsSize(size);
      useSettingsStore.getState().setDisplaySettings({ lyricsSize: size });
      updatePerformanceControl("lyrics_size", size);
    },

    setLyricsOffset: (offset: number) => {
      useUIPreferencesStore.getState().setLyricsOffset(offset);
      updatePerformanceControl("lyrics_offset", offset);
    },

    setAutoScrollEnabled: (enabled: boolean) => {
      useUIPreferencesStore.getState().setAutoScrollEnabled(enabled);
    },

    cleanup: () => {
      usePlaybackStateStore.getState().cleanup();
      usePlaybackStateStore.getState().stopTimeUpdate();
      clearLocalUpdates(lastLocalUpdate);
    },

    getWaveformData: () => {
      return usePlaybackStateStore.getState().getWaveformData();
    },

    getFrequencyData: () => {
      return usePlaybackStateStore.getState().getFrequencyData();
    },

    setMiniPlayerEnabled: (enabled: boolean) => {
      useUIPreferencesStore.getState().setMiniPlayerEnabled(enabled);
    },

    setMiniPlayerPosition: (position: MiniPlayerPosition) => {
      useUIPreferencesStore.getState().setMiniPlayerPosition(position);
    },

    dismissMiniPlayer: () => {
      useUIPreferencesStore.getState().dismissMiniPlayer();
    },

    updateFromWebSocket: (data: Partial<PerformanceState>) => {
      if (isLoadingNewSong) {
        logger.debug("Ignoring WebSocket update during song loading");
        return;
      }

      const audioControls = useAudioControlsStore.getState();
      const uiPreferences = useUIPreferencesStore.getState();

      if (data.current_song_id !== undefined) {
        set({ sessionSongId: data.current_song_id });
      }

      // Handle audio controls
      if (
        data.vocal_volume !== undefined &&
        !shouldIgnore(lastLocalUpdate, "vocal_volume", data.vocal_volume)
      ) {
        audioControls.setVocalVolume(data.vocal_volume);
      }
      if (
        data.backing_vocal_volume !== undefined &&
        !shouldIgnore(
          lastLocalUpdate,
          "backing_vocal_volume",
          data.backing_vocal_volume,
        )
      ) {
        audioControls.setBackingVocalVolume(data.backing_vocal_volume);
      }
      if (
        data.instrumental_volume !== undefined &&
        !shouldIgnore(
          lastLocalUpdate,
          "instrumental_volume",
          data.instrumental_volume,
        )
      ) {
        audioControls.setInstrumentalVolume(data.instrumental_volume);
      }
      if (data.headphones_volume !== undefined) {
        set({ headphonesAvailable: data.headphones_volume !== null });
        if (
          data.headphones_volume !== null &&
          !shouldIgnore(
            lastLocalUpdate,
            "headphones_volume",
            data.headphones_volume,
          )
        ) {
          audioControls.setHeadphonesVolume(data.headphones_volume);
        }
      }

      // Handle UI preferences
      if (
        data.lyrics_size !== undefined &&
        !shouldIgnore(lastLocalUpdate, "lyrics_size", data.lyrics_size)
      ) {
        uiPreferences.setLyricsSize(data.lyrics_size);
      }
      if (
        data.lyrics_offset !== undefined &&
        !shouldIgnore(lastLocalUpdate, "lyrics_offset", data.lyrics_offset)
      ) {
        uiPreferences.setLyricsOffset(data.lyrics_offset);
      }

      // Handle playback state
      if (data.is_playing !== undefined) {
        set({ isPlaying: data.is_playing });
      }
      if (
        data.current_time !== undefined &&
        !shouldIgnore(lastLocalUpdate, "current_time", data.current_time)
      ) {
        set({ currentTime: data.current_time });
      }
      if (data.duration !== undefined) {
        set({ duration: data.duration });
      }
    },
  };
});

/** The song on stage, whether this device plays it or only controls it. */
export const selectCurrentSongId = (state: KaraokePlayerState) =>
  state.songId || state.sessionSongId;

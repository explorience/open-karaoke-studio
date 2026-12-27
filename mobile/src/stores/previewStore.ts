import { AppState, Platform } from "react-native";
import {
  createAudioPlayer,
  setAudioModeAsync,
  type AudioPlayer,
  type AudioStatus,
} from "expo-audio";
import { create } from "zustand";

import { createLogger } from "@/lib/logger";
import { serverUrlFor } from "@/stores/serverStore";
import type { Song } from "@/types/Song";
import { getPreviewStartSeconds } from "@/utils/songUtils";

const logger = createLogger("store:preview");

/** At least this much of the song is left where a preview starts. */
const PREVIEW_ROOM_SEC = 30;
const VOLUME = 0.8;

export interface PreviewTrack {
  /** The same song always has the same key. */
  key: string;
  title: string;
  artist: string;
  url: string;
  startAt: number;
  volume: number;
}

/** A song from the songbook, starting past its intro and at an even level. */
export function songbookTrack(song: Song): PreviewTrack {
  const gain = 10 ** ((song.gainDb ?? 0) / 20);
  return {
    key: song.id,
    title: song.title,
    artist: song.artist,
    url: `/api/songs/${song.id}/download/original`,
    startAt: getPreviewStartSeconds(song.duration, PREVIEW_ROOM_SEC),
    volume: Math.min(1, VOLUME * gain),
  };
}

/** A song still on YouTube. */
export function youtubeTrack(
  videoId: string,
  title: string,
  artist: string,
): PreviewTrack {
  // An iPhone can't play YouTube's usual WebM audio.
  const format = Platform.OS === "ios" ? "?format=m4a" : "";
  return {
    key: `youtube:${videoId}`,
    title,
    artist,
    url: `/api/youtube/preview/${encodeURIComponent(videoId)}${format}`,
    startAt: 0,
    volume: VOLUME,
  };
}

export type PreviewStatus = "loading" | "playing" | "paused" | "error";

interface PreviewState {
  track: PreviewTrack | null;
  status: PreviewStatus;
  currentTime: number;
  duration: number;
  /** Play this track, or pause and resume the one already on. */
  toggle: (track: PreviewTrack) => void;
  seek: (seconds: number) => void;
  /** With a key, only when that track is the one on. */
  stop: (key?: string) => void;
}

const IDLE = {
  track: null,
  status: "paused",
  currentTime: 0,
  duration: 0,
} satisfies Partial<PreviewState>;

/**
 * Listening to a song on this phone before picking it. There is one player for
 * the whole app, so two previews can't play at once.
 */
export const usePreviewStore = create<PreviewState>((set, get) => {
  let player: AudioPlayer | null = null;
  /** The new file hasn't loaded yet: what the player reports is the old one's. */
  let starting = false;

  const onStatus = (status: AudioStatus) => {
    const { track } = get();
    if (!track || !player) return;

    if (status.error) {
      logger.warn("Preview failed:", status.error);
      starting = false;
      set({ status: "error" });
      return;
    }
    if (starting) {
      if (!status.isLoaded) return;
      starting = false;
      if (track.startAt > 0) void player.seekTo(track.startAt);
      player.play();
      set({ duration: status.duration || 0 });
      return;
    }
    if (status.didJustFinish) {
      player.pause();
      void player.seekTo(track.startAt);
      set({ status: "paused", currentTime: track.startAt });
      return;
    }
    set({
      status: status.playing
        ? status.isBuffering
          ? "loading"
          : "playing"
        : get().status === "loading" && status.isBuffering
          ? "loading"
          : "paused",
      currentTime: status.currentTime,
      duration: status.duration || get().duration,
    });
  };

  const getPlayer = (): AudioPlayer => {
    if (!player) {
      // Heard with the ringer off too, like any music app.
      void setAudioModeAsync({
        playsInSilentMode: true,
        interruptionMode: "doNotMix",
        shouldPlayInBackground: false,
      });
      player = createAudioPlayer(null, { updateInterval: 250 });
      player.addListener("playbackStatusUpdate", onStatus);
    }
    return player;
  };

  return {
    ...IDLE,

    toggle: (track) => {
      const audio = getPlayer();
      const now = get();
      if (now.track?.key === track.key && now.status !== "error") {
        if (now.status === "paused") {
          audio.play();
          set({ status: "loading" });
        } else if (!starting) {
          audio.pause();
          set({ status: "paused" });
        }
        return;
      }
      starting = true;
      audio.pause();
      audio.volume = track.volume;
      set({
        track,
        status: "loading",
        currentTime: track.startAt,
        duration: 0,
      });
      audio.replace({ uri: serverUrlFor(track.url) });
    },

    seek: (seconds) => {
      if (!player || starting || !get().track) return;
      void player.seekTo(seconds);
      set({ currentTime: seconds });
    },

    stop: (key) => {
      const { track } = get();
      if (!track || (key !== undefined && key !== track.key)) return;
      starting = false;
      set(IDLE);
      player?.pause();
      // Lets go of the file, so it stops downloading.
      player?.replace(null);
    },
  };
});

AppState.addEventListener("change", (state) => {
  if (state === "background") usePreviewStore.getState().stop();
});

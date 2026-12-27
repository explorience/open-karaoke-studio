import { create } from "zustand";

import { normalizeServerUrl } from "@/lib/serverAddress";
import { storage } from "@/lib/storage";

const STORAGE_KEY = "karaoke-server-url";

interface ServerState {
  /** `scheme://host[:port]`, or null until a code is scanned or one is typed. */
  serverUrl: string | null;
  setServerUrl: (url: string) => void;
}

/** The karaoke server this phone talks to. Kept between launches. */
export const useServerStore = create<ServerState>((set) => ({
  serverUrl:
    storage.get(STORAGE_KEY) ??
    normalizeServerUrl(process.env.EXPO_PUBLIC_SERVER_URL ?? ""),

  setServerUrl: (url) => {
    storage.set(STORAGE_KEY, url);
    set({ serverUrl: url });
  },
}));

/**
 * A server path (`/api/songs/1/thumbnail`) as a full address, for fetches,
 * images and audio. Full addresses pass through.
 */
export function serverUrlFor(path: string): string {
  if (!path.startsWith("/")) return path;
  return `${useServerStore.getState().serverUrl ?? ""}${path}`;
}

import { create } from "zustand";

import { apiFetch } from "@/lib/apiFetch";
import { createLogger } from "@/lib/logger";
import { storage } from "@/lib/storage";
import { toast } from "@/lib/toast";
import { sessionWebSocketService } from "@/services/sessionWebSocketService";
import { useServerStore } from "@/stores/serverStore";

const logger = createLogger("store:session");

const SESSION_STORAGE_KEY = "karaoke-performer-session";

/** How long a launch waits for the server before offering to try again. */
const RECOVERY_TIMEOUT_MS = 12_000;

/** What `/api/sessions/join-by-code` and `/{id}/info` answer with. */
interface SessionInfo {
  session_id: string;
  display_code: string;
  is_host: boolean;
  is_active: boolean;
  /** Hosted by a demo account: a guest who joins goes straight to adding a song. */
  is_demo: boolean;
  /** Matches `owner_tag` on this session's jobs. */
  owner_tag?: string | null;
}

/** Kept between launches so reopening the app puts the guest back in. */
interface StoredSession {
  serverUrl: string;
  sessionId: string;
  deviceId: string;
  displayName: string;
}

/** The server answered, and it said no. */
export class JoinRefusedError extends Error {
  constructor(readonly status: number) {
    super(`Joining failed with status ${status}`);
    this.name = "JoinRefusedError";
  }
}

/**
 * The guest half of the web app's session store, with the same field names:
 * the shared hooks and sockets read them.
 */
interface SessionState {
  sessionId: string | null;
  displayCode: string | null;
  /** Proves this phone is in the session. */
  deviceId: string | null;
  displayName: string | null;
  isStageDevice: boolean;
  isSessionOwner: boolean;
  deviceType: string;
  sessionInfo: SessionInfo | null;
  isConnected: boolean;
  isConnecting: boolean;
  /** True from launch until the stored session has been checked. */
  isRecovering: boolean;
  /** The stored session couldn't be checked: the server didn't answer. */
  recoveryFailed: boolean;

  joinSession: (
    serverUrl: string,
    code: string,
    displayName: string,
  ) => Promise<void>;
  recoverSession: () => Promise<void>;
  leaveSession: () => Promise<void>;
  clearSession: () => void;
}

const NO_SESSION = {
  sessionId: null,
  displayCode: null,
  deviceId: null,
  displayName: null,
  isStageDevice: false,
  isSessionOwner: false,
  deviceType: "performer",
  sessionInfo: null,
  isConnected: false,
  isConnecting: false,
  isRecovering: false,
  recoveryFailed: false,
} satisfies Partial<SessionState>;

const memberHeaders = (sessionId: string, deviceId: string) => ({
  "X-Session-ID": sessionId,
  "X-Device-ID": deviceId,
});

function readStoredSession(): StoredSession | null {
  const stored = storage.get(SESSION_STORAGE_KEY);
  if (!stored) return null;
  try {
    const record = JSON.parse(stored) as Partial<StoredSession>;
    const { serverUrl, sessionId, deviceId, displayName } = record;
    if (serverUrl && sessionId && deviceId && displayName) {
      return { serverUrl, sessionId, deviceId, displayName };
    }
  } catch (error) {
    logger.warn("Stored session is unreadable:", error);
  }
  return null;
}

export const useSessionStore = create<SessionState>()((set, get) => {
  const enter = (info: SessionInfo, deviceId: string, displayName: string) => {
    set({
      ...NO_SESSION,
      sessionId: info.session_id,
      displayCode: info.display_code,
      deviceId,
      displayName,
      sessionInfo: info,
      isConnected: true,
    });
    sessionWebSocketService.connectToSession(info.session_id, deviceId);
  };

  return {
    ...NO_SESSION,
    isRecovering: true,

    joinSession: async (serverUrl, code, displayName) => {
      set({ isConnecting: true });
      const previousServer = useServerStore.getState().serverUrl;
      useServerStore.getState().setServerUrl(serverUrl);

      try {
        const response = await apiFetch("/api/sessions/join-by-code", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            code,
            device_type: "performer",
            display_name: displayName,
          }),
        });
        if (!response.ok) throw new JoinRefusedError(response.status);

        const info = (await response.json()) as SessionInfo & {
          device_id: string;
        };
        const record: StoredSession = {
          serverUrl,
          sessionId: info.session_id,
          deviceId: info.device_id,
          displayName,
        };
        storage.set(SESSION_STORAGE_KEY, JSON.stringify(record));
        enter(info, info.device_id, displayName);
        logger.info("Joined session", info.display_code);
      } catch (error) {
        logger.warn("Couldn't join:", error);
        // An address that never answered isn't worth remembering.
        if (previousServer && !(error instanceof JoinRefusedError)) {
          useServerStore.getState().setServerUrl(previousServer);
        }
        set({ isConnecting: false });
        throw error;
      }
    },

    recoverSession: async () => {
      const stored = readStoredSession();
      if (!stored) {
        set({ isRecovering: false });
        return;
      }

      set({ isRecovering: true, recoveryFailed: false });
      const { serverUrl, sessionId, deviceId, displayName } = stored;
      useServerStore.getState().setServerUrl(serverUrl);

      const giveUp = new AbortController();
      const timer = setTimeout(() => giveUp.abort(), RECOVERY_TIMEOUT_MS);

      try {
        const response = await apiFetch(`/api/sessions/${sessionId}/info`, {
          headers: memberHeaders(sessionId, deviceId),
          signal: giveUp.signal,
        });
        if ([401, 403, 404, 410].includes(response.status)) {
          // Ended, or this phone was taken out of it.
          logger.info("The stored session is over");
          get().clearSession();
          toast("That session is over. Join with the code on the TV.");
          return;
        }
        if (!response.ok) throw new Error(`Status ${response.status}`);

        const info = (await response.json()) as SessionInfo;
        enter(info, deviceId, displayName);
        logger.info("Back in session", info.display_code);
      } catch (error) {
        // Keep the record: the session is probably still on, and joining
        // again would put a second phone on this singer.
        logger.warn("Couldn't check the stored session:", error);
        set({ isRecovering: false, recoveryFailed: true });
      } finally {
        clearTimeout(timer);
      }
    },

    leaveSession: async () => {
      const { sessionId, deviceId } = get();
      if (sessionId && deviceId) {
        // Not waited for: leaving works without a connection too.
        apiFetch(`/api/sessions/${sessionId}/leave`, {
          method: "POST",
          headers: memberHeaders(sessionId, deviceId),
        }).catch((error: unknown) =>
          logger.warn("Couldn't tell the server about leaving:", error),
        );
      }
      get().clearSession();
    },

    clearSession: () => {
      sessionWebSocketService.disconnect();
      storage.remove(SESSION_STORAGE_KEY);
      set(NO_SESSION);
    },
  };
});

// Registered once: the socket only ever speaks for the current session.
sessionWebSocketService.on("session_ended", () => {
  if (!useSessionStore.getState().sessionId) return;
  logger.info("The host ended the session");
  useSessionStore.getState().clearSession();
  toast("The host ended the session");
});

// The socket was refused. Ask over HTTP before throwing the guest out: this
// also happens when the opening message is lost on a bad connection.
sessionWebSocketService.on("auth_failed", (data) => {
  if (data.reason !== "not_a_member") return;
  void useSessionStore.getState().recoverSession();
});

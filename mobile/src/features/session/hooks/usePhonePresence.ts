import { useEffect, useState } from "react";
import { AppState } from "react-native";
import { usePathname, useRouter } from "expo-router";

import { createLogger } from "@/lib/logger";
import { sessionWebSocketService } from "@/services/sessionWebSocketService";
import { shouldOpenControls, usePresenceStore } from "@/stores/presenceStore";
import { useSessionStore } from "@/stores/sessionStore";

const logger = createLogger("hook:phone-presence");

const CONTROLS_PATH = "/controls";

/**
 * How long the server gets to answer after the app comes back. A phone cuts
 * the network of an app in the background without telling it, so the socket can
 * look open and be dead.
 */
const ANSWER_WITHIN_MS = 4000;

type CurrentItem = { id: string | number; performerId?: number | null };

/** Reconnect if the socket is closed, or doesn't answer when asked. */
function checkSocket(): () => void {
  if (!sessionWebSocketService.isConnectionActive()) {
    sessionWebSocketService.reconnect();
    return () => {};
  }
  const timer = setTimeout(() => {
    logger.info("No answer after coming back - reconnecting");
    sessionWebSocketService.reconnect();
  }, ANSWER_WITHIN_MS);
  const off = sessionWebSocketService.on("queue_updated", () =>
    clearTimeout(timer),
  );
  // Also how a song that started meanwhile gets noticed.
  sessionWebSocketService.requestQueueUpdate();
  return () => {
    clearTimeout(timer);
    off();
  };
}

/**
 * The phone's half of "your turn on the phone", wherever in the app they are:
 *
 * 1. Tell the server whether the app is on screen and showing the controls.
 *    The stage asks a singer to take their phone out when it isn't.
 * 2. Open the controls when this phone's song starts, once per song. Waits
 *    while `canNavigate` is false.
 */
export function usePhonePresence(canNavigate: boolean): void {
  const router = useRouter();
  const onControls = usePathname() === CONTROLS_PATH;
  const sessionId = useSessionStore((state) => state.sessionId);

  useEffect(() => {
    if (!sessionId) return;
    const report = () =>
      sessionWebSocketService.setPresence({
        // "inactive" is iOS pulling down a panel over the app: still there.
        visible: AppState.currentState !== "background",
        onControls,
      });
    report();
    const subscription = AppState.addEventListener("change", report);
    return () => subscription.remove();
  }, [sessionId, onControls]);

  useEffect(() => {
    if (!sessionId) return;
    let wasAway = false;
    let stopChecking = () => {};
    const subscription = AppState.addEventListener("change", (state) => {
      if (state === "background") {
        wasAway = true;
        stopChecking();
      } else if (state === "active" && wasAway) {
        wasAway = false;
        stopChecking = checkSocket();
      }
    });
    return () => {
      subscription.remove();
      stopChecking();
    };
  }, [sessionId]);

  // Only `current` matters here: the moment a song starts, the turn has
  // already moved on to whoever is next.
  const [current, setCurrent] = useState<CurrentItem | null>(null);
  useEffect(() => {
    if (!sessionId) return;
    const offJoined = sessionWebSocketService.on("queue_joined", () =>
      sessionWebSocketService.requestQueueUpdate(),
    );
    const offUpdated = sessionWebSocketService.on("queue_updated", (data) => {
      // A bare trigger says nothing about what is on.
      if ("current" in data) setCurrent(data.current ?? null);
    });
    return () => {
      offJoined();
      offUpdated();
      setCurrent(null);
    };
  }, [sessionId]);

  const myPerformerId = usePresenceStore((state) => state.myPerformerId);
  const autoOpenedItemId = usePresenceStore((state) => state.autoOpenedItemId);
  const markAutoOpened = usePresenceStore((state) => state.markAutoOpened);

  useEffect(() => {
    if (
      !canNavigate ||
      !current ||
      !shouldOpenControls({ current, myPerformerId, autoOpenedItemId })
    ) {
      return;
    }
    markAutoOpened(String(current.id));
    if (!onControls) {
      logger.info("This phone's song started - opening the controls");
      router.navigate(CONTROLS_PATH);
    }
  }, [
    canNavigate,
    current,
    myPerformerId,
    autoOpenedItemId,
    markAutoOpened,
    onControls,
    router,
  ]);
}

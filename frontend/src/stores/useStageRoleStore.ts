/**
 * Whether this tab is the stage: the one screen that plays the songs. The
 * server decides (`stage_role`); `pages/Stage.tsx` asks and shows the answer.
 *
 * The listener lives here rather than in the page because a stage can leave
 * `/stage` with its song still playing, and it has to go quiet all the same
 * when the stage moves to another screen.
 */

import { create } from "zustand";
import { sessionWebSocketService } from "@/services/sessionWebSocketService";
import { createLogger } from "@/lib/logger";
import { stageTabId } from "@/lib/stageTab";
import { useKaraokePlayerStore } from "./useKaraokePlayerStore";
import { useSessionStore } from "./sessionStore";
import { useSongCountdownStore } from "./useSongCountdownStore";

const logger = createLogger("store:stage-role");

/**
 * - `asking`: no answer yet.
 * - `active`: this tab is the stage.
 * - `standby`: another one is. This one plays nothing.
 * - `refused`: this browser isn't signed in as the host, or isn't in the session.
 */
export type StageTabRole = "asking" | "active" | "standby" | "refused";

interface StageRoleState {
  role: StageTabRole;
  /** False while the stage's own tab is away and its place is being kept. */
  stageConnected: boolean;
  /** Ask to be the stage of the session this tab is connected to. */
  claim: () => void;
  /** Make this tab the stage, whoever has it now. */
  moveHere: () => void;
  /** Give the stage up, unless this tab still has a song that can play. */
  leave: () => void;
}

export const useStageRoleStore = create<StageRoleState>((set) => ({
  role: "asking",
  stageConnected: false,
  claim: () => sessionWebSocketService.claimStage(stageTabId),
  moveHere: () => sessionWebSocketService.moveStageHere(stageTabId),
  leave: () => {
    if (useKaraokePlayerStore.getState().songId) return;
    sessionWebSocketService.releaseStage();
    set({ role: "asking" });
  },
}));

sessionWebSocketService.on("stage_role", ({ role, stage_connected }) => {
  logger.info("This tab's stage role:", role);
  if (role === "standby") {
    useSongCountdownStore.getState().clear();
    useKaraokePlayerStore.getState().dropSong();
  }
  useStageRoleStore.setState({ role, stageConnected: stage_connected });
});

sessionWebSocketService.on("permission_denied", ({ action }) => {
  if (action === "claim_stage") useStageRoleStore.setState({ role: "refused" });
});

// The socket stays closed after this, so no role will ever arrive. A tab that
// already has one keeps it: the stage's song plays on.
sessionWebSocketService.on("auth_failed", ({ reason }) => {
  if (
    reason === "not_a_member" &&
    useStageRoleStore.getState().role === "asking"
  )
    useStageRoleStore.setState({ role: "refused" });
});

// Being the stage belongs to one session. The next one asks again.
useSessionStore.subscribe((state, previous) => {
  if (!previous.sessionId || state.sessionId === previous.sessionId) return;
  sessionWebSocketService.releaseStage();
  useStageRoleStore.setState({ role: "asking", stageConnected: false });
});

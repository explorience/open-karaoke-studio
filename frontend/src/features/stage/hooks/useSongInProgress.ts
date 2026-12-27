/**
 * The song that starting another one would stop, or null. Paused and counting
 * in both count: someone is at the mic. A finished song, or one whose audio
 * didn't load, has nobody to interrupt.
 */

import { usePlaybackStateStore } from "@/stores/usePlaybackStateStore";
import type { KaraokeQueueItemWithSong } from "@/types/KaraokeQueue";
import { useStageQueue } from "../StageShellContext";

export function useSongInProgress(): KaraokeQueueItemWithSong | null {
  const current = useStageQueue()?.current ?? null;
  const isOver = usePlaybackStateStore(
    (state) => state.songEnded || Boolean(state.error),
  );
  return isOver ? null : current;
}

/**
 * useSingThis - the processing list's "Sing this": queue a finished song and
 * start it, under whoever's turn it is.
 *
 * The same queue-and-play path as the confirm screen's "Sing it now"
 * (useSongActions.handlePlayAs), and the same default singer the confirm
 * screen's picker starts on (pickDefaultSinger), so a song started from the
 * list is filed under the person the rotation says is up.
 *
 * With a song still going it opens the confirm screen instead, which says whose
 * song would stop.
 *
 * This is the one place a "Sing this" start happens. It only makes the song
 * current; the player's countdown runs for any song that becomes current.
 */

import { useSongActions } from "@/features/songs/hooks/useSongActions";
import { useRoster } from "@/hooks/api/useRoster";
import { useSessionStore } from "@/stores/sessionStore";
import type { Song } from "@/types/Song";
import { useStageQueue, useStageShell } from "../StageShellContext";
import { useSongInProgress } from "./useSongInProgress";
import { pickDefaultSinger } from "./useDefaultSinger";

export function useSingThis(song: Song) {
  const { handlePlayAs } = useSongActions(song);
  const queue = useStageQueue();
  const shell = useStageShell();
  const songInProgress = useSongInProgress();
  const displayCode = useSessionStore((s) => s.displayCode);
  const { data: roster = [] } = useRoster(displayCode || undefined);

  /** Resolves true once the song is playing, false if it isn't (yet). */
  const start = async (): Promise<boolean> => {
    if (songInProgress && shell) {
      shell.openConfirm(song);
      return false;
    }
    const singer = pickDefaultSinger(roster, queue?.turn);
    return handlePlayAs(singer || undefined);
  };

  return start;
}

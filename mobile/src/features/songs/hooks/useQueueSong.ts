import { useCallback, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { useAddToKaraokeQueue } from "@/hooks/api/useKaraokeQueue";
import { createLogger } from "@/lib/logger";
import { toast } from "@/lib/toast";
import { useSessionStore } from "@/stores/sessionStore";
import type { Song } from "@/types/Song";

const logger = createLogger("hook:queue-song");

/** Put a songbook song in the queue. Resolves to whether it got there. */
export function useQueueSong() {
  const queryClient = useQueryClient();
  const sessionId = useSessionStore((state) => state.sessionId);
  const ownName = useSessionStore((state) => state.displayName);
  const { mutateAsync } = useAddToKaraokeQueue(sessionId ?? undefined);
  const [isQueueing, setIsQueueing] = useState(false);

  /** Under this phone's own name unless `singer` says otherwise. */
  const queueSong = useCallback(
    async (song: Song, singer?: string): Promise<boolean> => {
      const name = singer ?? ownName;
      if (!name) return false;
      setIsQueueing(true);
      try {
        await mutateAsync({ songId: song.id, singer: name });
        toast.success(
          singer
            ? `Added “${song.title}” for ${singer}`
            : `Added “${song.title}” to the queue`,
        );
        void queryClient.invalidateQueries({ queryKey: ["karaoke-queue"] });
        return true;
      } catch (error) {
        logger.warn("Couldn't queue the song:", error);
        toast.error(`“${song.title}” didn't make the queue. Try again.`);
        return false;
      } finally {
        setIsQueueing(false);
      }
    },
    [mutateAsync, ownName, queryClient],
  );

  return { queueSong, isQueueing };
}

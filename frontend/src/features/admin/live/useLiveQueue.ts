/** The session's queue and the host's changes to it, for the Live page. */

import { useEffect } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { apiSend } from "@/hooks/api/useApi";
import { useQueue } from "@/hooks/api/useKaraokeQueue";
import { useProcessingIndicators } from "@/stores/processingIndicatorsStore";
import type { KaraokeQueueItemWithSong } from "@/types/KaraokeQueue";

export function canBeSung(item: KaraokeQueueItemWithSong): boolean {
  return !item.song.status || item.song.status === "processed";
}

/** The upcoming songs' new order with one of them moved a place. */
export function movedOrder(
  upcoming: KaraokeQueueItemWithSong[],
  id: number,
  step: 1 | -1,
): { id: number; position: number }[] {
  const ids = upcoming.map((item) => item.id);
  const from = ids.indexOf(id);
  const to = from + step;
  if (from >= 0 && to >= 0 && to < ids.length) {
    [ids[from], ids[to]] = [ids[to], ids[from]];
  }
  return ids.map((itemId, index) => ({ id: itemId, position: index + 1 }));
}

type QueueChange = {
  path: string;
  method: "post" | "put" | "delete";
  body?: object;
};

export function useLiveQueue(sessionId: string) {
  const queryClient = useQueryClient();
  const { data } = useQueue(sessionId);
  const current = data?.current ?? null;
  const upcoming = data?.upcoming ?? [];
  const turn = data?.turn ?? null;

  // A song finishing, failing or getting new lyrics doesn't send the queue
  // again, so follow the jobs of the songs in it.
  const songIds = (data?.items ?? []).map((item) => item.songId);
  const jobs = useProcessingIndicators((s) =>
    songIds.map((id) => s.processingSongs.get(id)?.status ?? "-").join(),
  );
  useEffect(() => {
    void queryClient.invalidateQueries({
      queryKey: ["karaoke-queue", sessionId],
    });
  }, [jobs, queryClient, sessionId]);

  // The server sends every change to the whole session, this page included.
  const change = useMutation<unknown, Error, QueueChange>({
    mutationFn: ({ path, method, body }) =>
      apiSend(
        `karaoke-queue/${path}?session_code=${sessionId}`,
        method,
        body ?? null,
      ),
    onError: (error) => toast.error(`That didn't work: ${error.message}`),
  });

  const next = upcoming[0];
  return {
    current,
    upcoming,
    /** Whose turn it is, as the TV's handoff screen shows it. */
    turn,
    isChanging: change.isPending,
    play: (id: number) => change.mutate({ path: `${id}/play`, method: "post" }),
    remove: (id: number) =>
      change.mutate({ path: String(id), method: "delete" }),
    singNext: (id: number) =>
      change.mutate({ path: `${id}/bump`, method: "post" }),
    move: (id: number, step: 1 | -1) =>
      change.mutate({
        path: "reorder",
        method: "put",
        body: { queue: movedOrder(upcoming, id, step) },
      }),
    /** The stage's Next. With nothing that can start, the song just stops. */
    skip: () =>
      next && canBeSung(next)
        ? change.mutate({ path: `${next.id}/play`, method: "post" })
        : change.mutate({ path: "skip", method: "post" }),
  };
}

export type LiveQueue = ReturnType<typeof useLiveQueue>;

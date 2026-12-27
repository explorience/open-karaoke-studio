import { useQueryClient } from "@tanstack/react-query";

import { useApiMutation, useApiQuery } from "@/hooks/api/useApi";
import type {
  BackingOnlyMoment,
  BreakMoment,
  InstrumentalInterval,
  SingingMapLine,
  SingingMapSongResponse,
  SingingMapSongRow,
} from "@/types/api.gen";

export type { SingingMapSongRow, SingingMapLine };

/** [start, end] in seconds. */
export type Span = [number, number];

/** One song in the Compare breaks list. */
export type BreaksSample = NonNullable<SingingMapSongRow["sample"]>;

/** What can be said about a moment, by ear. */
export type BreakCheckAnswer = SingingMapSongRow["answers"][number];

/** An instrumental break, in the shape the player reads. */
export type BreakInterval = InstrumentalInterval;

/** Something worth a listen, in song order. */
export type BreaksMoment = BreakMoment | BackingOnlyMoment;

export type SingingMapSong = SingingMapSongResponse;

const KEY = ["admin", "singing-map"] as const;

/** Songs with synced lyrics, most still to check first, and every answer
 * so far counted. Admins only. */
export function useSingingMapSongs() {
  return useApiQuery<
    {
      songs: SingingMapSongRow[];
      tally: Partial<Record<BreakCheckAnswer, number>>;
    },
    typeof KEY
  >(KEY, "admin/singing-map/songs");
}

/** One song's map, breaks and moments; measures it first if needed. */
export function useSingingMapSong(songId: string) {
  return useApiQuery<SingingMapSong, readonly [...typeof KEY, string]>(
    [...KEY, songId],
    `admin/singing-map/songs/${songId}`,
    { retry: false },
  );
}

/** Answer moments by ear; `answer: null` clears one. */
export function useSaveBreakChecks(songId: string) {
  const queryClient = useQueryClient();
  return useApiMutation<
    SingingMapSong,
    { answers: { key: string; answer: BreakCheckAnswer | null }[] }
  >(`admin/singing-map/songs/${songId}/checks`, "put", {
    onSuccess: (song) => {
      queryClient.setQueryData([...KEY, songId], song);
      queryClient.invalidateQueries({ queryKey: KEY, exact: true });
    },
  });
}

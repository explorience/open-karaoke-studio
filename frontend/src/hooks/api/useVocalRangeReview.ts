import { useQueryClient } from "@tanstack/react-query";

import { useApiMutation, useApiQuery } from "@/hooks/api/useApi";
import type {
  NoteRange,
  RangeMethod,
  RangeMoment,
  RangeResult,
  SheetMusicReference,
  VocalRangeSongResponse,
  VocalRangeSongRow,
  VocalRangeSongsResponse,
} from "@/types/api.gen";

export type {
  RangeMethod,
  RangeResult,
  NoteRange,
  VocalRangeSongRow,
  RangeMoment,
  SheetMusicReference,
};

/** Is this the note the lead sings here? */
export type MomentAnswer = NonNullable<RangeMoment["answer"]>;

export type SongKind = NonNullable<VocalRangeSongResponse["kind"]>;

export type VocalRangeList = VocalRangeSongsResponse;

export type VocalRangeSong = VocalRangeSongResponse;

const KEY = ["admin", "vocal-range"] as const;

/** `?methods=a,b`, or nothing for every method. */
const methodsQuery = (methods: string[] | undefined) =>
  methods ? `?methods=${methods.map(encodeURIComponent).join(",")}` : "";

/** The benchmark's test songs; empty where it wasn't run. `methods`
 * narrows the moments counted to those methods. */
export function useVocalRangeSongs(methods: string[] | undefined) {
  return useApiQuery<
    VocalRangeList,
    readonly [...typeof KEY, "list", string[] | undefined]
  >(
    [...KEY, "list", methods],
    `admin/vocal-range/songs${methodsQuery(methods)}`,
  );
}

export function useVocalRangeSong(
  songId: string,
  methods: string[] | undefined,
) {
  return useApiQuery<
    VocalRangeSong,
    readonly [...typeof KEY, "song", string, string[] | undefined]
  >(
    [...KEY, "song", songId, methods],
    `admin/vocal-range/songs/${encodeURIComponent(songId)}${methodsQuery(methods)}`,
    { retry: false },
  );
}

/** Answer moments, or the song's kind (key "kind"); `answer: null` clears one. */
export function useSaveVocalRangeAnswers(
  songId: string,
  methods: string[] | undefined,
) {
  const queryClient = useQueryClient();
  return useApiMutation<
    VocalRangeSong,
    {
      answers: { key: string; answer: MomentAnswer | SongKind | null }[];
      methods?: string[];
    }
  >(`admin/vocal-range/songs/${encodeURIComponent(songId)}/answers`, "put", {
    onSuccess: (song) => {
      queryClient.setQueryData([...KEY, "song", songId, methods], song);
      queryClient.invalidateQueries({ queryKey: [...KEY, "list"] });
    },
  });
}

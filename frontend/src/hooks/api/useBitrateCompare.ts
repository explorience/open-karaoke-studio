import { useQueryClient } from "@tanstack/react-query";

import {
  getAuthHeaders,
  handleUnauthorized,
  useApiMutation,
  useApiQuery,
} from "@/hooks/api/useApi";
import { apiFetch } from "@/lib/apiFetch";
import type {
  BitrateCompareResponse,
  BitrateCompareSong,
  TrialTally,
} from "@/types/api.gen";

export type { TrialTally, BitrateCompareSong };

export type BitrateStem = BitrateCompareSong["stems"][number];
export type BitrateVersion = "128" | "320" | "lossless";
/** A blind guess at which of A and B is 320k, as the page judged it. */
export type TrialAnswer = keyof TrialTally;

export type BitrateCompareList = BitrateCompareResponse;

const KEY = ["admin", "bitrate-compare"] as const;

export function useBitrateCompareSongs() {
  return useApiQuery<BitrateCompareList, typeof KEY>(
    KEY,
    "admin/bitrate-compare/songs",
  );
}

export function useSaveBitrateTrial() {
  const queryClient = useQueryClient();
  return useApiMutation<
    BitrateCompareList,
    {
      song_id: string;
      stem: BitrateStem;
      answer: TrialAnswer;
      at_seconds: number;
    }
  >("admin/bitrate-compare/trials", "post", {
    onSuccess: (list) => queryClient.setQueryData(KEY, list),
  });
}

/** One stem at one version, as FLAC bytes: the samples need the admin's
 * sign-in, so they're fetched rather than pointed at by an <audio>. */
export async function fetchBitrateSample(
  songId: string,
  stem: BitrateStem,
  version: BitrateVersion,
  signal: AbortSignal,
): Promise<ArrayBuffer> {
  const response = await apiFetch(
    `/api/admin/bitrate-compare/songs/${encodeURIComponent(songId)}/${stem}/${version}`,
    { headers: getAuthHeaders(), credentials: "include", signal },
  );
  if (!response.ok) {
    handleUnauthorized(response);
    throw new Error(
      `Couldn't load the ${version} ${stem} (${response.status})`,
    );
  }
  return response.arrayBuffer();
}

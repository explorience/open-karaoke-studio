import { useQueryClient } from "@tanstack/react-query";

import { useApiMutation, useApiQuery } from "@/hooks/api/useApi";
import type {
  KeyLabel,
  WordTimingExperiment,
  WordTimingMoment,
  WordTimingSongResponse,
  WordTimingSongRow,
} from "@/types/api.gen";

export type { WordTimingExperiment, WordTimingSongRow, WordTimingMoment };

/** Which timing followed the singing, by ear. */
export type WordTimingAnswer = NonNullable<WordTimingMoment["answer"]>;

/** One of an experiment's two timings. */
export type TimingSide = KeyLabel;

export type WordTimingSong = WordTimingSongResponse;

const KEY = ["admin", "word-timing"] as const;

/** Experiments found on this machine; empty where none were run. */
export function useWordTimingExperiments() {
  return useApiQuery<{ experiments: WordTimingExperiment[] }, typeof KEY>(
    KEY,
    "admin/word-timing/experiments",
  );
}

/** One experiment's songs, still to check first, and its answers counted. */
export function useWordTimingSongs(experimentId: string | undefined) {
  return useApiQuery<
    {
      experiment: WordTimingExperiment;
      songs: WordTimingSongRow[];
      tally: Partial<Record<WordTimingAnswer, number>>;
    },
    readonly [...typeof KEY, string | undefined]
  >(
    [...KEY, experimentId],
    `admin/word-timing/experiments/${experimentId}/songs`,
    { enabled: !!experimentId },
  );
}

export function useWordTimingSong(experimentId: string, songId: string) {
  return useApiQuery<WordTimingSong, readonly [...typeof KEY, string, string]>(
    [...KEY, experimentId, songId],
    `admin/word-timing/experiments/${experimentId}/songs/${songId}`,
    { retry: false },
  );
}

/** Answer moments by ear; `answer: null` clears one. */
export function useSaveWordTimingAnswers(experimentId: string, songId: string) {
  const queryClient = useQueryClient();
  return useApiMutation<
    WordTimingSong,
    { answers: { key: string; answer: WordTimingAnswer | null }[] }
  >(
    `admin/word-timing/experiments/${experimentId}/songs/${songId}/answers`,
    "put",
    {
      onSuccess: (song) => {
        queryClient.setQueryData([...KEY, experimentId, songId], song);
        queryClient.invalidateQueries({
          queryKey: [...KEY, experimentId],
          exact: true,
        });
      },
    },
  );
}

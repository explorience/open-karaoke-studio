import { useQueryClient } from "@tanstack/react-query";
import { apiSend, useApiMutation, useApiQuery } from "@/hooks/api/useApi";
import type {
  ArtistCreditsReport,
  BatchJobResponse,
  BatchRunResponse,
  LibraryNumbers,
  ReportCredit,
  ReportSong,
  WorkerStatusResponse,
} from "@/types/api.gen";

export type { ReportCredit, ReportSong, LibraryNumbers, ArtistCreditsReport };

export type JobKind = BatchRunResponse["kind"];

export type RunMode = BatchRunResponse["mode"];

/**
 * "interrupted": the worker stopped mid-run; it carries on when the worker starts.
 * "pausing": Pause was pressed; it stops after the song it's on.
 * "paused": stopped by Pause, GPU memory given back; it waits for Resume.
 */
export type RunStatus = BatchRunResponse["status"];

export type RepairReason =
  | "no_word_timing"
  | "plain_only"
  | "plain_timing"
  | "words_mismatch"
  | "reported";

export type BatchRun = BatchRunResponse;

export type BatchJob = BatchJobResponse;

export type WorkerStatus = WorkerStatusResponse;

const JOBS_KEY = ["admin-jobs"] as const;
const RUNS_KEY = ["admin-jobs", "runs"] as const;
const WORKERS_KEY = ["admin-workers"] as const;

// Quick while something runs, so progress moves. Slow otherwise, which still
// picks up alignment finishing song by song after its run has queued them.
const ACTIVE_POLL_MS = 3000;
const IDLE_POLL_MS = 30000;
const RUNS_POLL_MS = 10000;

export function useBatchJobs() {
  return useApiQuery<{ jobs: BatchJob[] }, typeof JOBS_KEY>(
    JOBS_KEY,
    "admin/jobs",
    {
      refetchInterval: (query) =>
        query.state.data?.jobs.some((job) => job.activeRun)
          ? ACTIVE_POLL_MS
          : IDLE_POLL_MS,
    },
  );
}

/** One job, for a page that follows just it: counting every job is slow. */
export function useBatchJob(kind: JobKind) {
  return useApiQuery<BatchJob, readonly ["admin-jobs", "one", JobKind]>(
    ["admin-jobs", "one", kind] as const,
    `admin/jobs/${kind}`,
    {
      refetchInterval: (query) =>
        query.state.data?.activeRun ? ACTIVE_POLL_MS : IDLE_POLL_MS,
    },
  );
}

export function useRecentRuns() {
  return useApiQuery<{ runs: BatchRun[] }, typeof RUNS_KEY>(
    RUNS_KEY,
    "admin/jobs/runs?limit=15",
    { refetchInterval: RUNS_POLL_MS },
  );
}

export function useWorkerStatus() {
  return useApiQuery<WorkerStatus, typeof WORKERS_KEY>(
    WORKERS_KEY,
    "admin/workers",
    { refetchInterval: IDLE_POLL_MS },
  );
}

export function useRunReport(runId: number | null) {
  return useApiQuery<
    { run: BatchRun; report: ArtistCreditsReport },
    readonly ["admin-jobs", "report", number | null]
  >(
    ["admin-jobs", "report", runId] as const,
    `admin/jobs/runs/${runId}/report`,
    {
      enabled: runId !== null,
      // A finished run's report never changes.
      staleTime: Infinity,
    },
  );
}

/** Invalidates the jobs list and recent runs (they share a key prefix). */
export function useRunJob() {
  const queryClient = useQueryClient();
  return useApiMutation<{ run: BatchRun }, { kind: JobKind; mode: RunMode }>(
    "admin/jobs/:kind/run",
    "post",
    {
      mutationFn: ({ kind, mode }) =>
        apiSend(`admin/jobs/${kind}/run?mode=${mode}`, "post"),
      onSettled: () => queryClient.invalidateQueries({ queryKey: JOBS_KEY }),
    },
  );
}

/** Pause or Resume a run; invalidates the jobs list and recent runs. */
function useRunAction(action: "pause" | "resume") {
  const queryClient = useQueryClient();
  return useApiMutation<{ run: BatchRun }, number>(
    `admin/jobs/runs/:id/${action}`,
    "post",
    {
      mutationFn: (runId) =>
        apiSend(`admin/jobs/runs/${runId}/${action}`, "post"),
      onSettled: () => queryClient.invalidateQueries({ queryKey: JOBS_KEY }),
    },
  );
}

export const usePauseRun = () => useRunAction("pause");
export const useResumeRun = () => useRunAction("resume");

export function useCancelRun() {
  const queryClient = useQueryClient();
  return useApiMutation<{ run: BatchRun }, number>(
    "admin/jobs/runs/:id/cancel",
    "post",
    {
      mutationFn: (runId) => apiSend(`admin/jobs/runs/${runId}/cancel`, "post"),
      onSettled: () => queryClient.invalidateQueries({ queryKey: JOBS_KEY }),
    },
  );
}

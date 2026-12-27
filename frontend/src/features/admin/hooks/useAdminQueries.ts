import { useApiQuery } from "@/hooks/api/useApi";
import type { Song } from "@/types/Song";
import type {
  AdminOverviewResponse,
  DuplicateSong,
  DuplicatesResponse,
  FlaggedSong,
  GhostRecord,
  IncompleteSong,
  LibraryAuditResponse,
  LibraryAuditSummary,
  MetadataAuditResponse,
  MetadataIssue,
  OrphanedDirectory,
  ScanRunResponse,
  YouTubeAccountResponse,
  YouTubeAccountStatus as YouTubeAccount,
} from "@/types/api.gen";

export type {
  GhostRecord,
  IncompleteSong,
  MetadataIssue,
  FlaggedSong,
  DuplicateSong,
  YouTubeAccountResponse,
};

/*
 * Server state the admin sections and the sidebar share. A section and the
 * sidebar call the same hook, so they read one cache entry.
 *
 * The three scans (disk check, metadata, duplicates) are expensive, so they
 * only run when someone presses the button: `enabled: false` plus a manual
 * `refetch()`. Their results never go stale or get collected, so leaving a
 * section and coming back shows the last result instead of an empty page.
 */

const KEEP_UNTIL_RESCAN = {
  enabled: false,
  staleTime: Infinity,
  gcTime: Infinity,
} as const;

// --- AcoustID review lists ---

export type FingerprintStatus =
  | "suggested"
  | "ambiguous"
  | "no_match"
  | "failed";

export const ACOUSTID_SONGS_KEY = "admin-acoustid-songs";

export function useSongsByFingerprintStatus(status: FingerprintStatus) {
  return useApiQuery<Song[], readonly [string, FingerprintStatus]>(
    [ACOUSTID_SONGS_KEY, status] as const,
    `songs/by-fingerprint-status?status=${status}&limit=500`,
  );
}

// --- Disk check (library audit) ---

export type OrphanedDir = OrphanedDirectory;

export type AuditSummary = LibraryAuditSummary;

export type AuditResult = LibraryAuditResponse;

export const LIBRARY_AUDIT_KEY = ["admin-scan", "library-audit"] as const;

export function useLibraryAudit() {
  return useApiQuery<AuditResult, typeof LIBRARY_AUDIT_KEY>(
    LIBRARY_AUDIT_KEY,
    "songs/library-audit",
    KEEP_UNTIL_RESCAN,
  );
}

export function countAuditIssues(summary: AuditSummary): number {
  return (
    summary.orphaned_count + summary.ghost_count + summary.incomplete_count
  );
}

// --- Metadata scan ---

export type Severity = MetadataIssue["severity"];

export type MetadataAuditResult = MetadataAuditResponse;

export const METADATA_AUDIT_KEY = ["admin-scan", "metadata-audit"] as const;

export function useMetadataAudit() {
  return useApiQuery<MetadataAuditResult, typeof METADATA_AUDIT_KEY>(
    METADATA_AUDIT_KEY,
    "songs/metadata-audit",
    KEEP_UNTIL_RESCAN,
  );
}

// --- Duplicates scan ---

export type DuplicatesResult = DuplicatesResponse;

export const DUPLICATES_KEY = ["admin-scan", "duplicates"] as const;

export function useDuplicatesScan() {
  return useApiQuery<DuplicatesResult, typeof DUPLICATES_KEY>(
    DUPLICATES_KEY,
    "songs/duplicates",
    KEEP_UNTIL_RESCAN,
  );
}

// --- Failed songs ---

export const FAILED_SONGS_KEY = ["admin-failed-songs"] as const;

/** Songs whose download or processing failed; the songbook hides them. */
export function useFailedSongs() {
  return useApiQuery<Song[], typeof FAILED_SONGS_KEY>(
    FAILED_SONGS_KEY,
    "admin/songs/failed",
  );
}

// --- YouTube account ---

export type YouTubeAccountStatus = YouTubeAccount["status"];

export const YOUTUBE_ACCOUNT_KEY = ["admin-youtube-account"] as const;

/** The account age-restricted songs are downloaded with. */
export function useYouTubeAccount() {
  return useApiQuery<YouTubeAccountResponse, typeof YOUTUBE_ACCOUNT_KEY>(
    YOUTUBE_ACCOUNT_KEY,
    "admin/youtube-account",
  );
}

// --- Overview ---

export type ScanKind = ScanRunResponse["kind"];

/** A finished hand-run scan, recorded the way batch runs are. */
export type ScanRun = ScanRunResponse;

export type AdminOverview = AdminOverviewResponse;

export const OVERVIEW_KEY = ["admin-overview"] as const;

// Quick while a batch run moves, so its bar does too.
const OVERVIEW_ACTIVE_POLL_MS = 3000;
const OVERVIEW_IDLE_POLL_MS = 30000;

/** Counts for the admin landing page. Refetches whenever the page mounts,
 * so a scan run in its section shows up on the way back. */
export function useAdminOverview() {
  return useApiQuery<AdminOverview, typeof OVERVIEW_KEY>(
    OVERVIEW_KEY,
    "admin/overview",
    {
      refetchInterval: (query) =>
        query.state.data?.jobs.some((job) => job.activeRun)
          ? OVERVIEW_ACTIVE_POLL_MS
          : OVERVIEW_IDLE_POLL_MS,
    },
  );
}

import type {
  JobData,
  SongArtistRef,
  SongResponse,
  SongSummary,
} from "./api.gen";

/** A song as lists send it: everything but the lyrics text. */
export type Song = SongSummary;

/** One song in full, from `GET /api/songs/{id}`. */
export type SongDetail = SongResponse;

export type SongStatus = Song["status"];
export type SongArtist = SongArtistRef;
export type JobStep = NonNullable<JobData["step"]>;
export type LyricsType = NonNullable<Song["lyricsType"]>;

export interface SongProcessingRequest {
  file: File;
  title?: string;
  artist?: string;
}

export interface SongProcessingStatus {
  id: string;
  song_id?: string | null; // Links to the songs table
  progress: number; // 0-100
  status: SongStatus;
  rawStatus?: JobData["status"]; // Backend job status before mapping to SongStatus
  message?: string | null;
  artist?: string | null;
  title?: string | null;
  engineType?: string | null; // Separation engine running the job (demucs, lyrics_alignment, ...)
  engine_type?: string; // Snake-case variant as delivered by some websocket payloads
  /** The pipeline step this job is on, or waiting for while queued. */
  step?: JobStep | null;
  /** Which session added it. Compare with the session's own `owner_tag`. */
  ownerTag?: string | null;
  createdAt?: string | null;
}

/**
 * A song's pipeline, in order. Lyrics alignment runs as a separate job, so a
 * song's timeline can span two jobs.
 */
export const JOB_STEPS = [
  "download",
  "separate",
  "align",
] as const satisfies JobStep[];

export interface LyricsResult {
  id: string;
  title: string;
  artist: string;
  lyrics: string;
  source: string;
}

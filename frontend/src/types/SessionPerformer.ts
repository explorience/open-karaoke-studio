import type { PerformerResponse, SungSongResponse } from "./api.gen";

export type SessionPerformer = PerformerResponse;

/** One song from a performer's history, across every night they've sung. */
export type SungSong = SungSongResponse;

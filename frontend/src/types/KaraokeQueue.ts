import type {
  QueueItemResponse,
  QueueStateResponse,
  SongInfo,
  TurnPerformer,
  TurnResponse,
} from "./api.gen";

export type { TurnPerformer };

/** The song as a queue item carries it, not the library's full record. */
export type QueueSong = SongInfo;

export type KaraokeQueueItemWithSong = QueueItemResponse;
export type KaraokeQueueItem = Omit<QueueItemResponse, "song">;

/** Whose turn it is: computed by the server, rendered by the handoff screen. */
export type SessionTurn = TurnResponse;

export type KaraokeQueueStateResponse = QueueStateResponse;

export interface KaraokeQueueState {
  items: KaraokeQueueItemWithSong[];
  currentSong: KaraokeQueueItemWithSong | null;
}

export interface AddToKaraokeQueueRequest {
  songId: string;
  singer: string;
}

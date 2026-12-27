/** Whole records for tests: the server's fields, empty unless a test sets them. */

import type { Song, SongArtist } from "@/types/Song";
import type { KaraokeQueueItemWithSong, QueueSong } from "@/types/KaraokeQueue";

export const makeSong = (fields: Partial<Song> = {}): Song => ({
  id: "song-1",
  title: "",
  artist: "",
  artists: [],
  duration: null,
  dateAdded: null,
  backingVocalPath: null,
  thumbnail: null,
  source: null,
  sourceUrl: null,
  videoId: null,
  videoIsAlbumArt: null,
  album: null,
  releaseDate: null,
  year: null,
  showName: null,
  language: null,
  lyricsType: null,
  lyricsHandPicked: false,
  lyricsFromTranscript: false,
  lyricsOptionId: null,
  explicit: null,
  albumHandSet: false,
  artistId: null,
  albumId: null,
  albumCoverUrl: null,
  engineType: null,
  vocalRangeLow: null,
  vocalRangeHigh: null,
  loudnessLufs: null,
  truePeakDbtp: null,
  gainDb: null,
  musicbrainzRecordingId: null,
  acoustidScore: null,
  acoustidFingerprintStatus: null,
  acoustidSuggestion: null,
  metadataConfirmed: false,
  status: "processed",
  errorMessage: null,
  failedAt: null,
  ...fields,
});

export const makeCredit = (
  id: number,
  name: string,
  role: SongArtist["role"],
): SongArtist => ({ id, name, role, creditedAs: null });

export const makeQueueItem = ({
  song,
  ...fields
}: Partial<Omit<KaraokeQueueItemWithSong, "song">> & {
  song?: Partial<QueueSong>;
} = {}): KaraokeQueueItemWithSong => {
  const songId = fields.songId ?? song?.id ?? "song-1";
  return {
    id: 1,
    songId,
    singer: "",
    performerId: null,
    position: 0,
    addedAt: null,
    song: {
      id: songId,
      title: "",
      artist: "",
      album: null,
      duration: null,
      coverArt: null,
      syncedLyrics: null,
      plainLyrics: null,
      status: "processed",
      lyricsFromTranscript: false,
      lyricsHandPicked: false,
      ...song,
    },
    ...fields,
  };
};

import type { Artist } from "@/hooks/api/useArtists";

export const LETTER_ROW_HEIGHT = 48;
export const ARTIST_ROW_HEIGHT = 76;

export type ArtistRow =
  { kind: "letter"; letter: string } | { kind: "artist"; artist: Artist };

export interface ArtistRows {
  rows: ArtistRow[];
  /** Distance of each row from the first, for jumping without measuring. */
  offsets: number[];
  /** Where each letter's row is. */
  letters: { letter: string; index: number }[];
}

/**
 * Artists under their letters, "#" (numbers and everything else) first. The
 * server already files them ("The Beatles" under B) and the list is sorted.
 */
export function buildArtistRows(artists: Artist[]): ArtistRows {
  const groups = new Map<string, Artist[]>();
  for (const artist of artists) {
    const letter = /^\d/.test(artist.firstLetter) ? "#" : artist.firstLetter;
    const group = groups.get(letter);
    if (group) group.push(artist);
    else groups.set(letter, [artist]);
  }

  const inOrder = [...groups.keys()].sort((a, b) =>
    a === "#" ? -1 : b === "#" ? 1 : a.localeCompare(b),
  );

  const result: ArtistRows = { rows: [], offsets: [], letters: [] };
  let offset = 0;
  const add = (row: ArtistRow, height: number) => {
    result.rows.push(row);
    result.offsets.push(offset);
    offset += height;
  };
  for (const letter of inOrder) {
    result.letters.push({ letter, index: result.rows.length });
    add({ kind: "letter", letter }, LETTER_ROW_HEIGHT);
    for (const artist of groups.get(letter) ?? []) {
      add({ kind: "artist", artist }, ARTIST_ROW_HEIGHT);
    }
  }
  return result;
}

/** "12 songs · appears on 3", or "Appears on 2 songs" for a guest artist. */
export function describeCounts({
  ownCount,
  featuredCount,
}: Pick<Artist, "ownCount" | "featuredCount">): string {
  const songs = (n: number) => `${n} ${n === 1 ? "song" : "songs"}`;
  if (ownCount === 0) return `Appears on ${songs(featuredCount)}`;
  if (featuredCount === 0) return songs(ownCount);
  return `${songs(ownCount)} · appears on ${featuredCount}`;
}

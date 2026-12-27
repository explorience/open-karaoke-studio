import {
  ARTIST_ROW_HEIGHT,
  buildArtistRows,
  describeCounts,
  LETTER_ROW_HEIGHT,
} from "@/features/library/artistRows";
import { sortLyricsResults } from "@/features/lyrics/components/LyricsFetchDialog";

const artist = (name: string, firstLetter: string, id = name.length) => ({
  id,
  name,
  sortName: name.toLowerCase(),
  firstLetter,
  ownCount: 1,
  featuredCount: 0,
  youtubeMusicArtistId: null,
  listed: true,
});

it("files artists under their letters, numbers first", () => {
  const { rows, offsets, letters } = buildArtistRows([
    artist("ABBA", "A"),
    artist("The Beatles", "B"),
    artist("4 Non Blondes", "4"),
    artist("!!!", "#"),
  ]);
  expect(
    rows.map((row) => (row.kind === "letter" ? row.letter : row.artist.name)),
  ).toEqual(["#", "4 Non Blondes", "!!!", "A", "ABBA", "B", "The Beatles"]);
  expect(letters).toEqual([
    { letter: "#", index: 0 },
    { letter: "A", index: 3 },
    { letter: "B", index: 5 },
  ]);
  // Where "A" starts: one letter row and two artists down.
  expect(offsets[3]).toBe(LETTER_ROW_HEIGHT + 2 * ARTIST_ROW_HEIGHT);
});

it("describes an artist's songs", () => {
  const counts = (ownCount: number, featuredCount: number) =>
    describeCounts({ ownCount, featuredCount });
  expect(counts(1, 0)).toBe("1 song");
  expect(counts(12, 3)).toBe("12 songs · appears on 3");
  expect(counts(0, 2)).toBe("Appears on 2 songs");
});

it("puts timed lyrics first, then the closest in length", () => {
  const option = (id: string, duration?: number, syncedLyrics?: string) => ({
    id,
    source: "lrclib",
    duration,
    syncedLyrics,
  });
  const sorted = sortLyricsResults(
    [
      option("plain", 200),
      option("unknown length", undefined, "[00:01.00]a"),
      option("far", 260, "[00:01.00]a"),
      option("close", 203, "[00:01.00]a"),
    ],
    200,
  );
  expect(sorted.map(({ id }) => id)).toEqual([
    "close",
    "far",
    "unknown length",
    "plain",
  ]);
});

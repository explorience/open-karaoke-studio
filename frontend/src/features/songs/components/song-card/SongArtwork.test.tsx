import { describe, expect, it } from "vitest";
import { makeSong } from "@/test/factories";
import { render, screen } from "@/test/utils";
import type { Song } from "@/types/Song";
import { SongArtwork } from "./SongArtwork";

const renderArtwork = (fields: Partial<Song>) =>
  render(
    <SongArtwork
      song={makeSong(fields)}
      artworkUrl={null}
      onPlay={() => {}}
      enablePreview={false}
    />,
  );

describe("SongArtwork", () => {
  it("says when the lyrics were written by AI", () => {
    renderArtwork({ lyricsFromTranscript: true });

    expect(screen.getByText("Lyrics by AI")).toBeInTheDocument();
  });

  it("says nothing about the lyrics when they came from a lyrics site", () => {
    renderArtwork({
      lyricsFromTranscript: false,
      lyricsType: "synced",
    });

    expect(screen.queryByText("Lyrics by AI")).not.toBeInTheDocument();
    expect(screen.queryByText("Synced")).not.toBeInTheDocument();
  });
});

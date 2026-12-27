import React, { useCallback, useMemo, useState } from "react";
import { StyleSheet, View } from "react-native";
import { ChevronLeft, ListPlus } from "lucide-react-native";

import { Artwork } from "@/components/Artwork";
import { Button } from "@/components/Button";
import { Sheet } from "@/components/Sheet";
import { Txt } from "@/components/Txt";
import { PreviewControl } from "@/features/songs/components/PreviewControl";
import { SingerPicker } from "@/features/songs/components/SingerPicker";
import { useQueueSong } from "@/features/songs/hooks/useQueueSong";
import { humanizeSongError } from "@/features/songs/utils/errorMessage";
import { useSongs } from "@/hooks/api/useSongs";
import { songbookTrack, usePreviewStore } from "@/stores/previewStore";
import { useSessionStore } from "@/stores/sessionStore";
import type { Song, SongDetail } from "@/types/Song";
import { formatTime } from "@/utils/formatters";

/** The words alone, from plain lyrics or timed ones. */
function lyricsText(song: SongDetail): string | null {
  if (song.plainLyrics) return song.plainLyrics.trim();
  if (!song.syncedLyrics) return null;
  return song.syncedLyrics
    .replace(/\[\d{2}:\d{2}\.\d{2,3}]/g, "")
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean)
    .join("\n");
}

const SongSheetBody: React.FC<{
  song: Song;
  open: boolean;
  onClose: () => void;
}> = ({ song: listed, open, onClose }) => {
  const ownName = useSessionStore((state) => state.displayName) ?? "";
  const { useSong, getArtworkUrl } = useSongs();
  // The list's copy shows at once; this one follows the song while it's open,
  // and is the only one with the lyrics text.
  const { data: detail, isLoading: lyricsLoading } = useSong(listed.id);
  const song = detail ?? listed;
  const { queueSong, isQueueing } = useQueueSong();
  const [pickingSinger, setPickingSinger] = useState(false);

  const track = useMemo(() => songbookTrack(song), [song]);
  const lyrics = useMemo(() => (detail ? lyricsText(detail) : null), [detail]);

  const queue = async (singer?: string) => {
    if (await queueSong(song, singer)) onClose();
  };

  const songError = humanizeSongError(song.errorMessage);

  const footer = pickingSinger ? undefined : song.status === "error" ? (
    <View style={styles.tight}>
      <Txt variant="strong" tone="error">
        This song couldn&apos;t be processed
      </Txt>
      {songError.hint && <Txt>{songError.hint}</Txt>}
      <Txt tone="dim">Ask the host to retry this song.</Txt>
    </View>
  ) : song.status !== "processed" ? (
    <Txt tone="dim" align="center">
      This song is still being made ready. You can queue it in a few minutes.
    </Txt>
  ) : (
    <>
      <Button
        title="Add to Queue"
        icon={ListPlus}
        busy={isQueueing}
        onPress={() => void queue()}
      />
      <Button
        title={`Not ${ownName}? Add it under your name`}
        variant="quiet"
        compact
        disabled={isQueueing}
        onPress={() => setPickingSinger(true)}
      />
    </>
  );

  return (
    <Sheet
      open={open}
      onClose={onClose}
      title={pickingSinger ? "Who's singing?" : undefined}
      footer={footer}
    >
      <View style={styles.header}>
        <Artwork
          uri={getArtworkUrl(song, "large")}
          swatchKey={song.id}
          size={88}
        />
        <View style={styles.titles}>
          <Txt variant="heading" numberOfLines={3}>
            {song.title}
          </Txt>
          <Txt tone="dim" numberOfLines={2}>
            {song.artist}
          </Txt>
          <Txt variant="small" tone="dim" numberOfLines={1}>
            {[song.album, song.duration ? formatTime(song.duration) : null]
              .filter(Boolean)
              .join(" · ")}
          </Txt>
        </View>
      </View>

      {pickingSinger ? (
        <>
          <SingerPicker
            borrowedFrom={ownName}
            busy={isQueueing}
            onPick={(name) => void queue(name)}
          />
          <Button
            title="Back to the song"
            icon={ChevronLeft}
            variant="quiet"
            onPress={() => setPickingSinger(false)}
          />
        </>
      ) : (
        <>
          {song.status === "processed" && (
            <View style={styles.tight}>
              <Txt variant="label" tone="dim">
                Preview
              </Txt>
              <PreviewControl track={track} />
            </View>
          )}
          {song.status !== "error" && (
            <View style={styles.tight}>
              <Txt variant="label" tone="dim">
                Lyrics
              </Txt>
              {song.lyricsFromTranscript && (
                <Txt tone="accent">
                  These lyrics were written by AI from the recording, so some
                  words may be wrong.
                </Txt>
              )}
              <Txt tone={lyrics ? "dim" : "faint"}>
                {lyrics ??
                  (lyricsLoading ? "Loading lyrics…" : "No lyrics available")}
              </Txt>
            </View>
          )}
        </>
      )}
    </Sheet>
  );
};

/**
 * One song sheet for a screen: `openSong(song)` shows it, and `sheet` goes at
 * the end of the screen.
 */
export function useSongSheet() {
  const [song, setSong] = useState<Song | null>(null);
  const [open, setOpen] = useState(false);

  const openSong = useCallback((next: Song) => {
    // Whatever was previewing makes way for this song's own preview.
    usePreviewStore.getState().stop();
    setSong(next);
    setOpen(true);
  }, []);

  const close = useCallback(() => {
    setOpen(false);
    usePreviewStore.getState().stop();
  }, []);

  const sheet = song && (
    <SongSheetBody key={song.id} song={song} open={open} onClose={close} />
  );
  return { openSong, sheet };
}

const styles = StyleSheet.create({
  header: { flexDirection: "row", gap: 14 },
  titles: { flex: 1, minWidth: 0, gap: 2 },
  tight: { gap: 6 },
});

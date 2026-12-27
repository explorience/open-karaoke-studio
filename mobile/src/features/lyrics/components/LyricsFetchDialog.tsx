import React, { useEffect, useMemo, useRef, useState } from "react";
import { Pressable, StyleSheet, View } from "react-native";
import { Search } from "lucide-react-native";

import { Button } from "@/components/Button";
import { Field } from "@/components/Field";
import { SheetPanel } from "@/components/Sheet";
import { Loading, Message } from "@/components/states";
import { Txt } from "@/components/Txt";
import {
  useLyricsSearch,
  type LyricsOption,
  type LyricsSearchRequest,
} from "@/hooks/api/useLyrics";
import { colors, radius } from "@/lib/theme";
import type { Song } from "@/types/Song";
import { formatTime } from "@/utils/formatters";

/** Lyrics someone chose, as `useLyricsFixes` saves them. */
export type LyricsResult = LyricsOption;

/** Timed lyrics first, then the ones made for a recording about this long. */
export function sortLyricsResults(
  options: LyricsOption[],
  songDuration: number | null | undefined,
): LyricsOption[] {
  const gap = ({ duration }: LyricsOption) =>
    songDuration && duration != null
      ? Math.abs(songDuration - duration)
      : Infinity;
  return [...options].sort((a, b) => {
    const timed = Number(!!b.syncedLyrics) - Number(!!a.syncedLyrics);
    if (timed !== 0) return timed;
    const [gapA, gapB] = [gap(a), gap(b)];
    return gapA === gapB ? 0 : gapA - gapB;
  });
}

const PREVIEW_LINES = 5;

const lyricsPreview = ({ plainLyrics, syncedLyrics }: LyricsOption) =>
  (plainLyrics || syncedLyrics || "")
    .replace(/\[[^\]]*]/g, "")
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean)
    .slice(0, PREVIEW_LINES)
    .join("\n");

interface LyricsFetchDialogProps {
  onClose: () => void;
  song: Song;
  isSaving: boolean;
  onLyricsSelected: (lyrics: LyricsResult) => void;
}

/** Search the lyrics sites for this song, starting as soon as it's shown. */
export const LyricsFetchDialog: React.FC<LyricsFetchDialogProps> = ({
  onClose,
  song,
  isSaving,
  onLyricsSelected,
}) => {
  const { data, loading, error, search } = useLyricsSearch();
  const [artist, setArtist] = useState(song.artist);
  const [title, setTitle] = useState(song.title);
  const [selected, setSelected] = useState<LyricsOption | null>(null);

  const runSearch = (request: LyricsSearchRequest) => {
    setSelected(null);
    void search({ provider: "syncedlyrics", ...request });
  };
  // Opens already searching for the song as it's listed.
  const searched = useRef(false);
  useEffect(() => {
    if (searched.current) return;
    searched.current = true;
    void search({
      provider: "syncedlyrics",
      artist: song.artist,
      title: song.title,
      album: song.album,
    });
  }, [search, song]);

  const results = useMemo(
    () => sortLyricsResults(data ?? [], song.duration),
    [data, song.duration],
  );
  const chosen = selected ?? results[0] ?? null;

  return (
    <SheetPanel
      onClose={onClose}
      title="Find different lyrics"
      footer={
        <Button
          title="Use these lyrics"
          busy={isSaving}
          disabled={!chosen || loading}
          onPress={() => chosen && onLyricsSelected(chosen)}
        />
      }
    >
      <Field
        accessibilityLabel="Artist"
        placeholder="Artist"
        value={artist}
        onChangeText={setArtist}
        autoCorrect={false}
      />
      <Field
        accessibilityLabel="Song"
        placeholder="Song"
        value={title}
        onChangeText={setTitle}
        autoCorrect={false}
        returnKeyType="search"
        onSubmitEditing={() => runSearch({ artist, title })}
      />
      <Button
        title="Search"
        icon={Search}
        variant="outline"
        busy={loading}
        disabled={!title.trim()}
        onPress={() =>
          runSearch({ artist: artist.trim(), title: title.trim() })
        }
      />

      {loading ? (
        <Loading label="Looking for lyrics…" />
      ) : error ? (
        <Message text="The search didn't load. Try again." />
      ) : results.length === 0 ? (
        <Message text="No lyrics found. Try another spelling." />
      ) : (
        results.map((option, index) => (
          <Pressable
            key={option.id || index}
            accessibilityRole="radio"
            accessibilityState={{ checked: option === chosen }}
            onPress={() => setSelected(option)}
            style={[styles.option, option === chosen && styles.chosen]}
          >
            <Txt variant="strong" numberOfLines={1}>
              {[option.trackName, option.artistName]
                .filter(Boolean)
                .join(" · ") || option.name}
            </Txt>
            <Txt variant="small" tone={option.syncedLyrics ? "accent" : "dim"}>
              {[
                option.syncedLyrics
                  ? "In time with the song"
                  : "Words only, no timing",
                option.duration ? formatTime(option.duration) : null,
              ]
                .filter(Boolean)
                .join(" · ")}
            </Txt>
            <Txt variant="small" tone="dim">
              {lyricsPreview(option)}
            </Txt>
          </Pressable>
        ))
      )}
      <View style={styles.end} />
    </SheetPanel>
  );
};

const styles = StyleSheet.create({
  option: {
    gap: 4,
    padding: 12,
    borderRadius: radius,
    borderWidth: 1,
    borderColor: colors.borderFaint,
    backgroundColor: colors.glass,
  },
  chosen: {
    borderColor: colors.primary,
    backgroundColor: colors.selectedFill,
  },
  end: { height: 4 },
});

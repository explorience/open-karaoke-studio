import React from "react";
import { Pressable, StyleSheet, View } from "react-native";

import { Artwork } from "@/components/Artwork";
import { Txt } from "@/components/Txt";
import { stepLabel } from "@/features/songs/processing/stepLabels";
import { useSongs } from "@/hooks/api/useSongs";
import { colors } from "@/lib/theme";
import { useProcessingIndicators } from "@/stores/processingIndicatorsStore";
import type { Song } from "@/types/Song";
import { formatTime } from "@/utils/formatters";

/** What stops a song being sung right now, in a few words; null when nothing. */
function useSongNotice(song: Song): string | null {
  const step = useProcessingIndicators(
    (state) => state.getStatus(song.id)?.step,
  );
  if (song.status === "processed") return null;
  if (song.status === "error") return "Couldn't be processed";
  return `${stepLabel(step)}…`;
}

interface SongItemProps {
  song: Song;
  onPress: (song: Song) => void;
}

export const SONG_ROW_HEIGHT = 68;

export const SongRow: React.FC<
  SongItemProps & {
    /** In place of the length on the right. */
    detail?: React.ReactNode;
  }
> = ({ song, onPress, detail }) => {
  const { getArtworkUrl } = useSongs();
  const notice = useSongNotice(song);
  return (
    <Pressable
      accessibilityRole="button"
      onPress={() => onPress(song)}
      style={({ pressed }) => [styles.row, pressed && styles.pressed]}
    >
      <Artwork
        uri={getArtworkUrl(song, "small")}
        swatchKey={song.id}
        size={52}
      />
      <View style={styles.texts}>
        <Txt variant="strong" numberOfLines={1}>
          {song.title}
        </Txt>
        <Txt variant="small" tone={notice ? "accent" : "dim"} numberOfLines={1}>
          {notice ?? song.artist}
        </Txt>
      </View>
      {detail ??
        (!!song.duration && (
          <Txt variant="number" tone="faint" size={16}>
            {formatTime(song.duration)}
          </Txt>
        ))}
    </Pressable>
  );
};

const CARD_WIDTH = 148;

export const SongCard: React.FC<SongItemProps> = ({ song, onPress }) => {
  const { getArtworkUrl } = useSongs();
  const notice = useSongNotice(song);
  return (
    <Pressable
      accessibilityRole="button"
      onPress={() => onPress(song)}
      style={({ pressed }) => [styles.card, pressed && styles.pressed]}
    >
      <Artwork
        uri={getArtworkUrl(song, "medium")}
        swatchKey={song.id}
        size={CARD_WIDTH - 2}
      />
      <View style={styles.cardTexts}>
        <Txt variant="strong" numberOfLines={1}>
          {song.title}
        </Txt>
        <Txt variant="small" tone={notice ? "accent" : "dim"} numberOfLines={1}>
          {notice ?? song.artist}
        </Txt>
      </View>
    </Pressable>
  );
};

const styles = StyleSheet.create({
  row: {
    minHeight: SONG_ROW_HEIGHT,
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    paddingVertical: 8,
    borderBottomWidth: 1,
    borderColor: colors.surfaceRaised,
  },
  texts: { flex: 1, minWidth: 0 },
  pressed: { opacity: 0.6 },
  card: {
    width: CARD_WIDTH,
    borderWidth: 1,
    borderColor: colors.borderFaint,
    backgroundColor: colors.surface,
  },
  cardTexts: { paddingHorizontal: 10, paddingVertical: 8 },
});

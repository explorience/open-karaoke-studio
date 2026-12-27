import React, { useState } from "react";
import { Pressable, StyleSheet, View } from "react-native";
import { Image } from "expo-image";

import { Button } from "@/components/Button";
import { Txt } from "@/components/Txt";
import { SongProgress } from "@/features/songs/add/SongProgress";
import {
  useAddSong,
  useSongRowState,
  type SongRowState,
} from "@/features/songs/components/add-song/addSongContext";
import {
  artistNames,
  thumbnailAt,
} from "@/features/songs/components/add-song/songText";
import {
  PreviewIcon,
  usePreviewStatus,
} from "@/features/songs/components/PreviewControl";
import type { SongInput } from "@/features/songs/hooks/useSongCreation";
import { useQueueSong } from "@/features/songs/hooks/useQueueSong";
import { useSongs } from "@/hooks/api/useSongs";
import { createLogger } from "@/lib/logger";
import { colors, radius } from "@/lib/theme";
import { toast } from "@/lib/toast";
import { usePreviewStore, youtubeTrack } from "@/stores/previewStore";
import type { YoutubeMusicSong } from "@/types/Youtube";
import { formatTime } from "@/utils/formatters";

const logger = createLogger("component:AddSongRow");

type Source = SongInput["source"];

/** "Queen · 5:54", or the album instead of the artist where that's a given. */
export const songDetails = (song: YoutubeMusicSong, withArtist: boolean) =>
  [
    withArtist ? artistNames(song) : song.album,
    song.durationSeconds ? formatTime(song.durationSeconds) : null,
  ]
    .filter(Boolean)
    .join(" · ");

/**
 * The song's state, moving on to "ready" by itself once it can be sung. The
 * search results only know what was in the songbook when they loaded.
 */
export function useAddState(song: YoutubeMusicSong): SongRowState {
  const state = useSongRowState(song);
  const { useSong } = useSongs();
  const added = useSong(state.kind === "processing" ? state.songId : "").data;
  if (state.kind !== "processing" || !added) return state;
  if (added.status === "processed") {
    return { kind: "ready", songId: state.songId };
  }
  return added.status === "error" ? { kind: "retry" } : state;
}

/** The song's picture, which plays and pauses its preview. */
export const PreviewArt: React.FC<{
  song: YoutubeMusicSong;
  size: number;
  /** Off for an album's tracks, which all have the same picture. */
  picture?: boolean;
}> = ({ song, size, picture = true }) => {
  const toggle = usePreviewStore((state) => state.toggle);
  const track = song.videoId
    ? youtubeTrack(song.videoId, song.title ?? "", artistNames(song))
    : null;
  const status = usePreviewStatus(track?.key ?? null);
  const uri = picture ? thumbnailAt(song, size * 2) : undefined;
  return (
    <Pressable
      disabled={!track}
      accessibilityRole="button"
      accessibilityLabel={`${status === "playing" ? "Pause" : "Preview"} ${song.title}`}
      onPress={() => track && toggle(track)}
      style={({ pressed }) => [
        styles.art,
        { width: size, height: size },
        !picture && { borderRadius: size / 2 },
        pressed && styles.pressed,
      ]}
    >
      {uri && (
        <Image
          source={{ uri }}
          contentFit="cover"
          style={StyleSheet.absoluteFill}
        />
      )}
      {track && (
        <View style={[styles.play, !!uri && styles.playOnArt]}>
          <PreviewIcon status={status} />
        </View>
      )}
    </Pressable>
  );
};

const SingItButton: React.FC<{ songId: string; wide: boolean }> = ({
  songId,
  wide,
}) => {
  const { fetchSong } = useSongs();
  const { queueSong } = useQueueSong();
  const [busy, setBusy] = useState(false);

  const singIt = async () => {
    setBusy(true);
    try {
      await queueSong(await fetchSong(songId));
    } catch (error) {
      logger.warn("Couldn't load the songbook's copy:", error);
      toast.error("That song didn't load. Try again.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Button
      title="Sing it"
      variant="outline"
      compact={!wide}
      busy={busy}
      onPress={() => void singIt()}
    />
  );
};

/** What can be done with this song now: add it, sing it, or wait for it. */
export const AddButton: React.FC<{
  song: YoutubeMusicSong;
  state: SongRowState;
  source: Source;
  /** The best match's full-width button. */
  wide?: boolean;
}> = ({ song, state, source, wide = false }) => {
  const { addSong } = useAddSong();
  switch (state.kind) {
    case "add":
      return (
        <Button
          title={wide ? "Add to songbook" : "Add"}
          accessibilityLabel={`Add ${song.title} to the songbook`}
          compact={!wide}
          onPress={() => addSong(song, source)}
        />
      );
    case "retry":
      return (
        <Button
          title="Try again"
          variant="outline"
          compact={!wide}
          onPress={() => addSong(song, source)}
        />
      );
    case "adding":
      return (
        <Button
          title="Adding"
          variant="outline"
          compact={!wide}
          busy
          onPress={() => {}}
        />
      );
    case "ready":
      return (
        <View style={[styles.ready, wide && styles.readyWide]}>
          <Txt variant="small" tone="dim">
            In the songbook
          </Txt>
          <SingItButton songId={state.songId} wide={wide} />
        </View>
      );
    case "processing":
      return (
        <Txt
          variant="small"
          tone="primary"
          align={wide ? "center" : "right"}
          style={!wide && styles.status}
        >
          Getting it ready…
        </Txt>
      );
    case "unavailable":
      return (
        <Txt variant="small" tone="faint" align="right" style={styles.status}>
          Not available
        </Txt>
      );
  }
};

interface AddSongRowProps {
  song: YoutubeMusicSong;
  subtitle?: string | null;
  picture?: boolean;
  source?: Source;
}

/** One song in any of the add-song lists. */
export const AddSongRow: React.FC<AddSongRowProps> = ({
  song,
  subtitle,
  picture = true,
  source = "youtube_music",
}) => {
  const state = useAddState(song);
  return (
    <View style={styles.item}>
      <View style={styles.row}>
        <PreviewArt song={song} size={picture ? 56 : 48} picture={picture} />
        <View style={styles.texts}>
          <Txt variant="strong" numberOfLines={2}>
            {song.title}
          </Txt>
          {!!subtitle && (
            <Txt variant="small" tone="dim" numberOfLines={1}>
              {subtitle}
            </Txt>
          )}
        </View>
        <AddButton song={song} state={state} source={source} />
      </View>
      {state.kind === "processing" && <SongProgress songId={state.songId} />}
    </View>
  );
};

const styles = StyleSheet.create({
  item: {
    paddingVertical: 9,
    borderBottomWidth: 1,
    borderColor: colors.surfaceRaised,
  },
  row: { flexDirection: "row", alignItems: "center", gap: 12 },
  texts: { flex: 1, minWidth: 0 },
  art: {
    alignItems: "center",
    justifyContent: "center",
    overflow: "hidden",
    borderRadius: radius,
    backgroundColor: colors.surfaceRaised,
  },
  play: { alignItems: "center", justifyContent: "center" },
  playOnArt: {
    width: 38,
    height: 38,
    borderRadius: 19,
    backgroundColor: colors.overlay,
  },
  pressed: { opacity: 0.6 },
  ready: { alignItems: "flex-end", gap: 3 },
  readyWide: { alignItems: "stretch" },
  status: { width: 92 },
});

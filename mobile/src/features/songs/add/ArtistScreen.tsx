import React, { useState } from "react";
import {
  FlatList,
  Pressable,
  ScrollView,
  StyleSheet,
  View,
} from "react-native";
import { useLocalSearchParams, useRouter } from "expo-router";
import { Disc3, User } from "lucide-react-native";

import { Artwork } from "@/components/Artwork";
import { BackHeader } from "@/components/BackHeader";
import { Button } from "@/components/Button";
import { Screen } from "@/components/Screen";
import { Loading, Message } from "@/components/states";
import { Txt } from "@/components/Txt";
import { AddSongRow } from "@/features/songs/add/AddSongRow";
import {
  loadErrorText,
  thumbnailAt,
} from "@/features/songs/components/add-song/songText";
import {
  useYoutubeMusicArtist,
  useYoutubeMusicArtistSongs,
} from "@/hooks/api/useYoutubeMusic";
import type { YoutubeMusicRelease } from "@/types/Youtube";

const TILE_SIZE = 140;
/** How many singles or remixes show before "See all". */
const TILES_SHOWN = 8;

/** "2026 · Single": the year, and the kind when it isn't an album. */
const releaseDetails = ({ year, type }: YoutubeMusicRelease) =>
  [
    year,
    type && type.toLowerCase() !== "album"
      ? type.charAt(0).toUpperCase() + type.slice(1)
      : null,
  ]
    .filter(Boolean)
    .join(" · ");

const ReleaseTile: React.FC<{ release: YoutubeMusicRelease }> = ({
  release,
}) => {
  const router = useRouter();
  const { browseId } = release;
  return (
    <Pressable
      disabled={!browseId}
      accessibilityRole="button"
      onPress={() =>
        browseId &&
        router.push({
          pathname: "/add/album/[id]",
          params: { id: browseId },
        })
      }
      style={({ pressed }) => [styles.tile, pressed && styles.pressed]}
    >
      <Artwork
        uri={thumbnailAt(release, TILE_SIZE * 2)}
        swatchKey={release.title ?? ""}
        size={TILE_SIZE}
        icon={Disc3}
      />
      <Txt variant="strong" size={16} numberOfLines={2}>
        {release.title}
      </Txt>
      <Txt variant="small" tone="dim">
        {releaseDetails(release)}
      </Txt>
    </Pressable>
  );
};

/** Releases in a row that scrolls sideways, oldest first. */
const ReleaseRow: React.FC<{
  label: string;
  releases: YoutubeMusicRelease[];
  /** Show only this many until "See all" is tapped. */
  limit?: number;
}> = ({ label, releases, limit }) => {
  const [showAll, setShowAll] = useState(false);
  if (releases.length === 0) return null;
  const shown = limit && !showAll ? releases.slice(0, limit) : releases;
  return (
    <View style={styles.section}>
      <Txt variant="label" tone="primary" style={styles.inset}>
        {label}
      </Txt>
      <FlatList
        horizontal
        data={shown}
        keyExtractor={(release, index) => release.browseId ?? String(index)}
        renderItem={({ item }) => <ReleaseTile release={item} />}
        showsHorizontalScrollIndicator={false}
        contentContainerStyle={styles.tiles}
      />
      {shown.length < releases.length && (
        <Button
          title={`See all ${releases.length} ${label.toLowerCase()}`}
          variant="quiet"
          compact
          onPress={() => setShowAll(true)}
        />
      )}
    </View>
  );
};

/** One artist on YouTube Music: albums first, then their popular songs. */
export const ArtistScreen: React.FC = () => {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { data, isLoading, error, refetch } = useYoutubeMusicArtist(id);
  const [showAllSongs, setShowAllSongs] = useState(false);
  const allSongs = useYoutubeMusicArtistSongs(id, showAllSongs);

  if (!data) {
    return (
      <Screen>
        <BackHeader title="" fallback="/add" />
        {isLoading || !error ? (
          <Loading />
        ) : (
          <Message
            title="This artist didn't load"
            text={loadErrorText(error)}
            onRetry={() => void refetch()}
          />
        )}
      </Screen>
    );
  }

  const { artist, albums, singles, remixes } = data;
  const name = artist.name ?? "";
  const songs = (showAllSongs && allSongs.data) || data.topSongs;
  const isEmpty =
    songs.length + albums.length + singles.length + remixes.length === 0;

  return (
    <Screen>
      <BackHeader title={name} fallback="/add" />
      <ScrollView contentContainerStyle={styles.content}>
        <View style={[styles.top, styles.inset]}>
          <Artwork
            uri={thumbnailAt(artist, 176)}
            swatchKey={name}
            size={88}
            round
            icon={User}
          />
          <View style={styles.fill}>
            <Txt variant="title">{name}</Txt>
            {artist.subscribers && (
              <Txt variant="small" tone="dim">
                {artist.subscribers} subscribers
              </Txt>
            )}
          </View>
        </View>

        <ReleaseRow label="Albums" releases={albums} />

        {songs.length > 0 && (
          <View style={[styles.section, styles.inset]}>
            <Txt variant="label" tone="primary">
              Popular songs
            </Txt>
            <View>
              {songs.map((song, index) => (
                <AddSongRow
                  key={song.videoId ?? index}
                  song={song}
                  subtitle={song.album}
                />
              ))}
            </View>
            {data.hasMoreSongs &&
              !allSongs.data &&
              (allSongs.error ? (
                <Message
                  text="The rest didn't load."
                  onRetry={() => void allSongs.refetch()}
                />
              ) : (
                <Button
                  title="Show all popular songs"
                  variant="outline"
                  busy={showAllSongs && allSongs.isLoading}
                  onPress={() => setShowAllSongs(true)}
                />
              ))}
          </View>
        )}

        <ReleaseRow label="Singles" releases={singles} limit={TILES_SHOWN} />
        <ReleaseRow label="Remixes" releases={remixes} limit={TILES_SHOWN} />

        {isEmpty && (
          <Message text={`No songs from ${name} on YouTube Music.`} />
        )}
      </ScrollView>
    </Screen>
  );
};

const styles = StyleSheet.create({
  fill: { flex: 1, minWidth: 0 },
  content: { gap: 26, paddingBottom: 28 },
  inset: { paddingHorizontal: 16 },
  top: { flexDirection: "row", alignItems: "center", gap: 14 },
  section: { gap: 10 },
  tiles: { gap: 12, paddingHorizontal: 16 },
  tile: { width: TILE_SIZE, gap: 4 },
  pressed: { opacity: 0.6 },
});

import React from "react";
import { FlatList, StyleSheet, View } from "react-native";
import { useLocalSearchParams } from "expo-router";
import { Disc3 } from "lucide-react-native";

import { Artwork } from "@/components/Artwork";
import { BackHeader } from "@/components/BackHeader";
import { Screen } from "@/components/Screen";
import { Loading, Message } from "@/components/states";
import { Txt } from "@/components/Txt";
import { AddSongRow } from "@/features/songs/add/AddSongRow";
import {
  loadErrorText,
  thumbnailAt,
} from "@/features/songs/components/add-song/songText";
import { useYoutubeMusicAlbum } from "@/hooks/api/useYoutubeMusic";
import { formatTime } from "@/utils/formatters";

/** One album or single on YouTube Music: its cover, then every track. */
export const AlbumScreen: React.FC = () => {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { data, isLoading, error, refetch } = useYoutubeMusicAlbum(id);

  if (!data) {
    return (
      <Screen>
        <BackHeader title="" fallback="/add" />
        {isLoading || !error ? (
          <Loading />
        ) : (
          <Message
            title="This album didn't load"
            text={loadErrorText(error)}
            onRetry={() => void refetch()}
          />
        )}
      </Screen>
    );
  }

  const { album, tracks } = data;
  const artists = album.artists.map((artist) => artist.name).join(", ");
  return (
    <Screen>
      <BackHeader title={album.title ?? ""} fallback="/add" />
      <FlatList
        data={tracks}
        keyExtractor={(track, index) => track.videoId ?? String(index)}
        renderItem={({ item }) => (
          <AddSongRow
            song={item}
            picture={false}
            subtitle={
              item.durationSeconds ? formatTime(item.durationSeconds) : null
            }
          />
        )}
        ListHeaderComponent={
          <View style={styles.top}>
            <Artwork
              uri={thumbnailAt(album, 256)}
              swatchKey={album.title ?? ""}
              size={128}
              icon={Disc3}
            />
            <View style={styles.fill}>
              <Txt variant="heading">{album.title}</Txt>
              <Txt variant="small" tone="dim">
                {[artists, album.type, album.year].filter(Boolean).join(" · ")}
              </Txt>
            </View>
          </View>
        }
        ListEmptyComponent={
          <Message text="No tracks on YouTube Music for this one." />
        }
        contentContainerStyle={styles.content}
      />
    </Screen>
  );
};

const styles = StyleSheet.create({
  fill: { flex: 1, minWidth: 0, gap: 4 },
  content: { paddingHorizontal: 16, paddingBottom: 28 },
  top: {
    flexDirection: "row",
    alignItems: "flex-end",
    gap: 14,
    paddingBottom: 14,
  },
});

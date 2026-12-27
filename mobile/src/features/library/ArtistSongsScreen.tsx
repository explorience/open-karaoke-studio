import React from "react";
import { SectionList, StyleSheet, View } from "react-native";
import { useLocalSearchParams, useRouter } from "expo-router";
import { Theater, Users } from "lucide-react-native";

import { Artwork } from "@/components/Artwork";
import { BackHeader } from "@/components/BackHeader";
import { Button } from "@/components/Button";
import { Screen } from "@/components/Screen";
import { Loading, Message } from "@/components/states";
import { Txt } from "@/components/Txt";
import { SongRow } from "@/features/songs/components/SongItem";
import { useSongSheet } from "@/features/songs/components/SongSheet";
import {
  useInfiniteArtistSongs,
  useInfiniteShowSongs,
} from "@/hooks/api/useArtistSongs";
import { colors } from "@/lib/theme";

const PAGE_SIZE = 200;

/** One artist's (or show's) songs in the songbook, then where they guest. */
export const ArtistSongsScreen: React.FC = () => {
  const router = useRouter();
  const params = useLocalSearchParams<{
    id: string;
    name: string;
    show?: string;
    browseId?: string;
  }>();
  const { name } = params;
  const isShow = params.show === "1";
  const { openSong, sheet } = useSongSheet();

  const artistSongs = useInfiniteArtistSongs(
    isShow ? null : Number(params.id),
    PAGE_SIZE,
  );
  const showSongs = useInfiniteShowSongs(name, PAGE_SIZE, { enabled: isShow });
  const {
    songs,
    isLoading,
    error,
    hasNextPage,
    isFetchingNextPage,
    fetchNextPage,
  } = isShow ? showSongs : artistSongs;

  const sections = [
    { title: "", data: songs.filter((song) => song.role !== "featured") },
    {
      title: "Appears on",
      data: songs.filter((song) => song.role === "featured"),
    },
  ].filter((section) => section.data.length > 0);

  const findMore = () =>
    params.browseId
      ? router.navigate({
          pathname: "/add/artist/[id]",
          params: { id: params.browseId },
        })
      : router.navigate({
          pathname: "/add",
          params: { q: name, findArtist: "1", openTopArtist: "" },
        });

  return (
    <Screen>
      <BackHeader title={name} fallback="/" />
      <SectionList
        sections={sections}
        keyExtractor={(song) => song.id}
        renderItem={({ item }) => <SongRow song={item} onPress={openSong} />}
        renderSectionHeader={({ section }) =>
          section.title ? (
            <Txt variant="label" tone="primary" style={styles.section}>
              {section.title}
            </Txt>
          ) : null
        }
        stickySectionHeadersEnabled={false}
        ListHeaderComponent={
          <View style={styles.portrait}>
            <Artwork
              uri={isShow ? null : `/api/artists/${params.id}/image`}
              swatchKey={name}
              size={120}
              icon={isShow ? Theater : Users}
            />
          </View>
        }
        ListEmptyComponent={
          isLoading ? (
            <Loading />
          ) : (
            <Message
              text={error ? "The songs didn't load." : "No songs here yet."}
            />
          )
        }
        ListFooterComponent={
          isLoading ? undefined : (
            <View style={styles.more}>
              <Txt tone="dim">Not the one you wanted?</Txt>
              <Button
                title={`Find more from ${name}`}
                variant="outline"
                onPress={findMore}
              />
            </View>
          )
        }
        onEndReached={() =>
          hasNextPage && !isFetchingNextPage && fetchNextPage()
        }
        contentContainerStyle={styles.content}
      />
      {sheet}
    </Screen>
  );
};

const styles = StyleSheet.create({
  content: { paddingHorizontal: 16, paddingBottom: 24 },
  portrait: { alignItems: "center", paddingVertical: 10 },
  section: { paddingTop: 24, paddingBottom: 4 },
  more: {
    gap: 10,
    marginTop: 24,
    paddingTop: 18,
    borderTopWidth: 1,
    borderColor: colors.borderFaint,
  },
});

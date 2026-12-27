import React, { useCallback, useMemo, useRef, useState } from "react";
import {
  Alert,
  FlatList,
  Keyboard,
  Pressable,
  StyleSheet,
  View,
} from "react-native";
import { useRouter } from "expo-router";
import {
  ChevronRight,
  LogOut,
  Search,
  Theater,
  Users,
} from "lucide-react-native";

import { Artwork } from "@/components/Artwork";
import { Button } from "@/components/Button";
import { Field } from "@/components/Field";
import { Screen } from "@/components/Screen";
import { Loading, Message } from "@/components/states";
import { Txt } from "@/components/Txt";
import {
  ARTIST_ROW_HEIGHT,
  buildArtistRows,
  describeCounts,
  LETTER_ROW_HEIGHT,
  type ArtistRow,
} from "@/features/library/artistRows";
import { LetterBar } from "@/features/library/LetterBar";
import { SongsYouveSung } from "@/features/library/SongsYouveSung";
import { SongCard, SongRow } from "@/features/songs/components/SongItem";
import { useSongSheet } from "@/features/songs/components/SongSheet";
import { useArtists, type Artist } from "@/hooks/api/useArtists";
import { useSongs } from "@/hooks/api/useSongs";
import { useDebouncedValue } from "@/hooks/useDebouncedValue";
import { swatchIndex } from "@/lib/swatch";
import { colors, swatches } from "@/lib/theme";
import { useSessionStore } from "@/stores/sessionStore";
import type { Song } from "@/types/Song";

const SEARCH_DELAY_MS = 500;

type Tab = "recent" | "sung";

const SessionBar: React.FC = () => {
  const displayName = useSessionStore((state) => state.displayName);
  const displayCode = useSessionStore((state) => state.displayCode);
  const leaveSession = useSessionStore((state) => state.leaveSession);

  const confirmLeave = () =>
    Alert.alert(
      "Leave the karaoke?",
      "Songs you've queued stay in the queue. You can join again with the code on the TV.",
      [
        { text: "Stay", style: "cancel" },
        {
          text: "Leave",
          style: "destructive",
          onPress: () => void leaveSession(),
        },
      ],
    );

  return (
    <View style={styles.sessionBar}>
      <Txt tone="dim" numberOfLines={1} style={styles.fill}>
        Singing as <Txt variant="strong">{displayName}</Txt>
        {"  "}
        <Txt variant="number" tone="accent" size={17}>
          {displayCode}
        </Txt>
      </Txt>
      <Button
        title="Leave"
        icon={LogOut}
        variant="quiet"
        compact
        accessibilityLabel="Leave the karaoke"
        onPress={confirmLeave}
      />
    </View>
  );
};

const RecentlyAdded: React.FC<{ onOpen: (song: Song) => void }> = ({
  onOpen,
}) => {
  const { useSongs: useSongList } = useSongs();
  const { data, isLoading, error, refetch } = useSongList({
    limit: 48,
    sort_by: "date_added",
    direction: "desc",
  });
  if (isLoading) return <Loading />;
  if (error) {
    return (
      <Message text="The songs didn't load." onRetry={() => void refetch()} />
    );
  }
  if (!data?.length) {
    return (
      <Message text="The songbook is empty. Use “Add a song” to put the first one in." />
    );
  }
  return (
    <FlatList
      horizontal
      data={data}
      keyExtractor={(song) => song.id}
      renderItem={({ item }) => <SongCard song={item} onPress={onOpen} />}
      showsHorizontalScrollIndicator={false}
      contentContainerStyle={styles.cards}
    />
  );
};

const SongResults: React.FC<{ term: string; onOpen: (song: Song) => void }> = ({
  term,
  onOpen,
}) => {
  const { useSongs: useSongList } = useSongs();
  const { data, isLoading, error, refetch } = useSongList({
    q: term,
    limit: 24,
    offset: 0,
    sort: "relevance",
    direction: "desc",
  });
  if (isLoading) return <Loading />;
  if (error) {
    return (
      <Message text="The search didn't load." onRetry={() => void refetch()} />
    );
  }
  const songs = data ?? [];
  return (
    <View style={styles.results}>
      <Txt variant="label" tone="primary">
        Songs
      </Txt>
      {songs.length === 0 && (
        <Txt tone="dim" style={styles.nothing}>
          No songs in the songbook for “{term}”.
        </Txt>
      )}
      {songs.map((song) => (
        <SongRow key={song.id} song={song} onPress={onOpen} />
      ))}
    </View>
  );
};

const ArtistItem = React.memo<{
  artist: Artist;
  onPress: (artist: Artist) => void;
}>(function ArtistItem({ artist, onPress }) {
  return (
    <Pressable
      accessibilityRole="button"
      onPress={() => onPress(artist)}
      style={({ pressed }) => [styles.artist, pressed && styles.pressed]}
    >
      <Artwork
        uri={artist.isShow ? null : `/api/artists/${artist.id}/image`}
        swatchKey={artist.name}
        size={56}
        icon={artist.isShow ? Theater : Users}
      />
      <View style={styles.fill}>
        <Txt variant="strong" size={18} numberOfLines={1}>
          {artist.name}
        </Txt>
        <Txt variant="small" tone="dim" numberOfLines={1}>
          {describeCounts(artist)}
        </Txt>
      </View>
      <ChevronRight size={20} color={colors.foregroundFaint} />
    </Pressable>
  );
});

const LetterRow: React.FC<{ letter: string }> = ({ letter }) => (
  <View style={styles.letterRow}>
    <Txt variant="heading" style={{ color: swatches[swatchIndex(letter)] }}>
      {letter}
    </Txt>
  </View>
);

/** The songs ready to sing: search them, or browse what's new and by artist. */
export const SongbookScreen: React.FC = () => {
  const router = useRouter();
  const { openSong, sheet } = useSongSheet();
  const [text, setText] = useState("");
  const debounced = useDebouncedValue(text.trim(), SEARCH_DELAY_MS);
  // Clearing the box goes back to browsing at once.
  const term = text.trim() ? debounced : "";
  const [tab, setTab] = useState<Tab>("recent");

  const { artists, isLoading, error } = useArtists({ search: term });
  const { rows, offsets, letters } = useMemo(
    () => buildArtistRows(artists),
    [artists],
  );

  const list = useRef<FlatList<ArtistRow>>(null);
  const [headerHeight, setHeaderHeight] = useState(0);
  // The letters show once the artists are what's on screen.
  const [atArtists, setAtArtists] = useState(false);

  const openArtist = useCallback(
    (artist: Artist) => {
      Keyboard.dismiss();
      router.push({
        pathname: "/artist",
        params: {
          id: String(artist.id),
          name: artist.name,
          show: artist.isShow ? "1" : "",
          browseId: artist.youtubeMusicArtistId ?? "",
        },
      });
    },
    [router],
  );

  const jumpTo = (letter: string) => {
    const row = letters.find((entry) => entry.letter === letter);
    if (!row) return;
    list.current?.scrollToOffset({
      offset: headerHeight + offsets[row.index],
      animated: false,
    });
  };

  const header = (
    <View
      onLayout={({ nativeEvent }) => setHeaderHeight(nativeEvent.layout.height)}
    >
      {term ? (
        <SongResults term={term} onOpen={openSong} />
      ) : (
        <View style={styles.browse}>
          <View style={styles.tabs} accessibilityRole="tablist">
            <Button
              title="Recently Added"
              variant="row"
              compact
              selected={tab === "recent"}
              onPress={() => setTab("recent")}
              style={styles.fill}
            />
            <Button
              title="Songs You've Sung"
              variant="row"
              compact
              selected={tab === "sung"}
              onPress={() => setTab("sung")}
              style={styles.fill}
            />
          </View>
          {tab === "recent" ? (
            <RecentlyAdded onOpen={openSong} />
          ) : (
            <SongsYouveSung onOpen={openSong} />
          )}
        </View>
      )}
      <Txt variant="label" tone="primary" style={styles.artistsLabel}>
        {term ? "Artists" : "Browse by artist"}
      </Txt>
    </View>
  );

  return (
    <Screen>
      <SessionBar />
      <View style={styles.search}>
        <Field
          icon={Search}
          accessibilityLabel="Search songs and artists"
          placeholder="Search songs and artists"
          value={text}
          onChangeText={setText}
          onClear={() => setText("")}
          autoCorrect={false}
          returnKeyType="search"
        />
      </View>
      <View style={styles.fill}>
        <FlatList
          ref={list}
          data={rows}
          keyExtractor={(row) =>
            row.kind === "letter"
              ? `letter-${row.letter}`
              : `artist-${row.artist.id}`
          }
          renderItem={({ item }) =>
            item.kind === "letter" ? (
              <LetterRow letter={item.letter} />
            ) : (
              <ArtistItem artist={item.artist} onPress={openArtist} />
            )
          }
          getItemLayout={(_data, index) => ({
            index,
            length:
              rows[index]?.kind === "letter"
                ? LETTER_ROW_HEIGHT
                : ARTIST_ROW_HEIGHT,
            offset: headerHeight + (offsets[index] ?? 0),
          })}
          ListHeaderComponent={header}
          ListEmptyComponent={
            isLoading ? (
              <Loading />
            ) : (
              <Message
                text={error ? "The artists didn't load." : "No artists found."}
              />
            )
          }
          keyboardShouldPersistTaps="handled"
          keyboardDismissMode="on-drag"
          scrollEventThrottle={100}
          onScroll={({ nativeEvent }) =>
            setAtArtists(nativeEvent.contentOffset.y > headerHeight - 160)
          }
          contentContainerStyle={styles.content}
        />
        {atArtists && letters.length > 3 && (
          <LetterBar
            letters={letters.map((entry) => entry.letter)}
            onLetter={jumpTo}
          />
        )}
      </View>
      {sheet}
    </Screen>
  );
};

const styles = StyleSheet.create({
  fill: { flex: 1, minWidth: 0 },
  sessionBar: {
    flexDirection: "row",
    alignItems: "center",
    paddingLeft: 16,
    paddingRight: 6,
  },
  search: { paddingHorizontal: 16, paddingBottom: 12 },
  content: { paddingBottom: 24 },
  browse: { gap: 14 },
  tabs: { flexDirection: "row", gap: 10, paddingHorizontal: 16 },
  cards: { gap: 12, paddingHorizontal: 16 },
  results: { paddingHorizontal: 16 },
  nothing: { paddingVertical: 14 },
  artistsLabel: { paddingHorizontal: 16, paddingTop: 26, paddingBottom: 4 },
  letterRow: {
    height: LETTER_ROW_HEIGHT,
    justifyContent: "flex-end",
    paddingHorizontal: 16,
    paddingBottom: 6,
  },
  artist: {
    height: ARTIST_ROW_HEIGHT,
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    paddingLeft: 16,
    paddingRight: 38,
    borderBottomWidth: 1,
    borderColor: colors.surfaceRaised,
  },
  pressed: { opacity: 0.6 },
});

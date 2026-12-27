import React, { useEffect, useState } from "react";
import { Pressable, ScrollView, StyleSheet, View } from "react-native";
import { Image } from "expo-image";
import { useLocalSearchParams, useRouter } from "expo-router";
import { ChevronDown, ChevronUp } from "lucide-react-native";

import { Button } from "@/components/Button";
import { Screen } from "@/components/Screen";
import { Loading, Message } from "@/components/states";
import { Txt } from "@/components/Txt";
import {
  AddButton,
  AddSongRow,
  PreviewArt,
  songDetails,
  useAddState,
} from "@/features/songs/add/AddSongRow";
import { SearchBox } from "@/features/songs/add/SearchBox";
import { SongProgress } from "@/features/songs/add/SongProgress";
import {
  loadErrorText,
  thumbnailAt,
} from "@/features/songs/components/add-song/songText";
import { useYoutubeMusicSearch } from "@/hooks/api/useYoutubeMusic";
import { useYoutubeVideoSearch } from "@/hooks/useYoutubeVideoSearch";
import { colors } from "@/lib/theme";
import type {
  YoutubeMusicArtistSearchResult,
  YoutubeMusicSong,
  YoutubeVideoSearchResult,
} from "@/types/Youtube";

/** Names compared the way a guest would: case and accents ignored. */
const nameKey = (name: string) =>
  name.normalize("NFD").replace(/[̀-ͯ]/g, "").trim().toLowerCase();

const useOpenArtist = () => {
  const router = useRouter();
  return (id: string) =>
    router.push({ pathname: "/add/artist/[id]", params: { id } });
};

const Section: React.FC<{ title: string; children: React.ReactNode }> = ({
  title,
  children,
}) => (
  <View style={styles.section}>
    <Txt variant="label" tone="primary" accessibilityRole="header">
      {title}
    </Txt>
    {children}
  </View>
);

const BestMatch: React.FC<{ song: YoutubeMusicSong }> = ({ song }) => {
  const state = useAddState(song);
  const openArtist = useOpenArtist();
  return (
    <View style={styles.best}>
      <View style={styles.bestTop}>
        <PreviewArt song={song} size={96} />
        <View style={styles.fill}>
          <Txt variant="heading" numberOfLines={3}>
            {song.title}
          </Txt>
          <View style={styles.artists}>
            {song.artists.map(({ id, name }, index) => (
              <Txt
                key={`${name}-${index}`}
                variant="strong"
                accessibilityRole={id ? "link" : undefined}
                onPress={id ? () => openArtist(id) : undefined}
                style={id ? styles.link : undefined}
              >
                {name}
                {index < song.artists.length - 1 ? ", " : ""}
              </Txt>
            ))}
          </View>
          <Txt variant="small" tone="dim" numberOfLines={2}>
            {songDetails(song, false)}
          </Txt>
        </View>
      </View>
      <AddButton song={song} state={state} source="youtube_music" wide />
      {state.kind === "processing" && <SongProgress songId={state.songId} />}
    </View>
  );
};

const OtherVersions: React.FC<{ songs: YoutubeMusicSong[] }> = ({ songs }) => {
  const [open, setOpen] = useState(false);
  const Chevron = open ? ChevronUp : ChevronDown;
  return (
    <View>
      <Pressable
        accessibilityRole="button"
        accessibilityState={{ expanded: open }}
        onPress={() => setOpen(!open)}
        style={styles.versions}
      >
        <View style={styles.fill}>
          <Txt variant="strong">
            {songs.length === 1
              ? "1 other version of this song"
              : `${songs.length} other versions of this song`}
          </Txt>
          <Txt variant="small" tone="dim">
            Covers, live takes, remixes and remakes
          </Txt>
        </View>
        <Chevron size={20} color={colors.foregroundDim} />
      </Pressable>
      {open &&
        songs.map((song, index) => (
          <AddSongRow
            key={song.videoId ?? index}
            song={song}
            subtitle={songDetails(song, true)}
          />
        ))}
    </View>
  );
};

const ArtistChips: React.FC<{ artists: YoutubeMusicArtistSearchResult[] }> = ({
  artists,
}) => {
  const openArtist = useOpenArtist();
  return (
    <View style={styles.chips}>
      {artists.map((artist) => (
        <Pressable
          key={artist.browseId}
          accessibilityRole="button"
          onPress={() => openArtist(artist.browseId)}
          style={({ pressed }) => [styles.chip, pressed && styles.pressed]}
        >
          <Image
            source={{ uri: thumbnailAt(artist, 80) }}
            style={styles.avatar}
          />
          <Txt variant="strong" numberOfLines={1}>
            {artist.name}
          </Txt>
        </Pressable>
      ))}
    </View>
  );
};

/** A plain YouTube video as a song: the channel stands in for the artist. */
const videoAsSong = (video: YoutubeVideoSearchResult): YoutubeMusicSong => ({
  videoId: video.id,
  title: video.title,
  artists: video.channel ? [{ id: null, name: video.channel }] : [],
  artist: video.channel,
  album: null,
  albumId: null,
  durationSeconds: video.duration || null,
  isExplicit: false,
  thumbnails: video.thumbnail
    ? [{ url: video.thumbnail, width: null, height: null }]
    : [],
  trackNumber: null,
  library: video.library,
});

const YouTubeResults: React.FC<{ query: string; onBack: () => void }> = ({
  query,
  onBack,
}) => {
  const { data, isLoading, error, refetch } = useYoutubeVideoSearch({ query });
  return (
    <Section title="YouTube">
      <Button
        title="Back to YouTube Music results"
        variant="outline"
        compact
        onPress={onBack}
      />
      {isLoading ? (
        <Loading />
      ) : error ? (
        <Message
          title="YouTube search didn't load"
          text={loadErrorText(error)}
          onRetry={() => void refetch()}
        />
      ) : data.length === 0 ? (
        <Message text={`Nothing on YouTube for “${query}”.`} />
      ) : (
        data.map((video) => {
          const song = videoAsSong(video);
          return (
            <AddSongRow
              key={video.id}
              song={song}
              source="youtube"
              subtitle={songDetails(song, true)}
            />
          );
        })
      )}
    </Section>
  );
};

/** What the search is also asked to do once its results are in. */
interface OpenArtistWish {
  /** From an artist in the songbook: open the one with exactly this name. */
  findArtist: boolean;
  /** A picked suggestion: open the artist if that's the top result. */
  openTopArtist: boolean;
}

const MusicResults: React.FC<
  OpenArtistWish & {
    query: string;
    /** The wish is granted (or can't be), so coming back doesn't repeat it. */
    onWishDone: () => void;
    onSearchYouTube: () => void;
  }
> = ({ query, findArtist, openTopArtist, onWishDone, onSearchYouTube }) => {
  const router = useRouter();
  const { data, isLoading, error, refetch } = useYoutubeMusicSearch(query);

  useEffect(() => {
    if (!data || !(findArtist || openTopArtist)) return;
    // A near miss must not land on someone else, and "creep" is an artist too:
    // so an exact name, or YouTube Music's own top result.
    const id = findArtist
      ? data.artists.find((a) => nameKey(a.name) === nameKey(query))?.browseId
      : data.topArtistId;
    onWishDone();
    if (id) router.push({ pathname: "/add/artist/[id]", params: { id } });
  }, [data, findArtist, openTopArtist, query, onWishDone, router]);

  if (isLoading) return <Loading />;
  if (error) {
    return (
      <Message
        title="Search didn't load"
        text={loadErrorText(error)}
        onRetry={() => void refetch()}
      />
    );
  }
  if (!data) return null;
  const { bestMatch, otherSongs, otherVersions, artists } = data;

  return (
    <View style={styles.results}>
      {!bestMatch && artists.length === 0 && (
        <Message
          title={`No songs found for “${query}”`}
          text="Check the spelling, or search YouTube below."
        />
      )}
      {bestMatch && (
        <Section title="Best match">
          <BestMatch song={bestMatch} />
        </Section>
      )}
      {otherSongs.length > 0 && (
        <Section title="Other songs">
          <View>
            {otherSongs.map((song, index) => (
              <AddSongRow
                key={song.videoId ?? index}
                song={song}
                subtitle={songDetails(song, true)}
              />
            ))}
          </View>
        </Section>
      )}
      {otherVersions.length > 0 && <OtherVersions songs={otherVersions} />}
      {artists.length > 0 && (
        <Section title="Artists">
          <ArtistChips artists={artists} />
        </Section>
      )}
      <View style={styles.fallback}>
        <Txt variant="strong">Can&apos;t find it?</Txt>
        <Txt variant="small" tone="dim">
          Search all of YouTube instead. Sound and song details may be rougher.
        </Txt>
        <Button
          title={`Search YouTube for “${query}”`}
          variant="outline"
          onPress={onSearchYouTube}
        />
      </View>
    </View>
  );
};

/** "Add a song": search YouTube Music for one that isn't in the songbook. */
export const SearchScreen: React.FC = () => {
  const router = useRouter();
  const params = useLocalSearchParams<{
    q?: string;
    findArtist?: string;
    openTopArtist?: string;
  }>();
  const query = params.q?.trim() ?? "";
  // Plain YouTube results belong to the search that asked for them.
  const [youtubeQuery, setYoutubeQuery] = useState<string | null>(null);

  return (
    <Screen>
      <ScrollView
        keyboardShouldPersistTaps="handled"
        keyboardDismissMode="on-drag"
        contentContainerStyle={styles.content}
      >
        <Txt variant="title" style={styles.title}>
          Add a song
        </Txt>
        <SearchBox
          key={`box:${query}`}
          query={query}
          onSearch={(next, how) => {
            setYoutubeQuery(null);
            router.setParams({
              q: next,
              findArtist: "",
              openTopArtist: how === "picked" ? "1" : "",
            });
          }}
        />
        {!query ? (
          <Txt tone="dim">
            Search for a song or an artist. New songs take a few minutes to get
            ready to sing.
          </Txt>
        ) : youtubeQuery === query ? (
          <YouTubeResults query={query} onBack={() => setYoutubeQuery(null)} />
        ) : (
          <MusicResults
            key={`results:${query}`}
            query={query}
            findArtist={params.findArtist === "1"}
            openTopArtist={params.openTopArtist === "1"}
            onWishDone={() =>
              router.setParams({ findArtist: "", openTopArtist: "" })
            }
            onSearchYouTube={() => setYoutubeQuery(query)}
          />
        )}
      </ScrollView>
    </Screen>
  );
};

const styles = StyleSheet.create({
  fill: { flex: 1, minWidth: 0 },
  content: { padding: 16, paddingBottom: 28, gap: 18 },
  title: { marginTop: 4 },
  results: { gap: 26 },
  section: { gap: 10 },
  best: {
    gap: 14,
    padding: 14,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.surface,
  },
  bestTop: { flexDirection: "row", alignItems: "center", gap: 14 },
  artists: { flexDirection: "row", flexWrap: "wrap" },
  link: { color: colors.secondary, paddingVertical: 4 },
  versions: {
    minHeight: 64,
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    padding: 14,
    borderWidth: 1,
    borderStyle: "dashed",
    borderColor: colors.border,
  },
  chips: { flexDirection: "row", flexWrap: "wrap", gap: 10 },
  chip: {
    maxWidth: "100%",
    minHeight: 50,
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    paddingLeft: 6,
    paddingRight: 16,
    borderRadius: 25,
    backgroundColor: colors.surfaceRaised,
  },
  avatar: {
    width: 38,
    height: 38,
    borderRadius: 19,
    backgroundColor: colors.surfaceHover,
  },
  pressed: { opacity: 0.6 },
  fallback: {
    gap: 10,
    paddingTop: 18,
    borderTopWidth: 1,
    borderColor: colors.borderFaint,
  },
});

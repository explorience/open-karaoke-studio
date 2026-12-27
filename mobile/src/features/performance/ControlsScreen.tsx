import React, { useCallback, useEffect } from "react";
import { ScrollView, StyleSheet, View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { MoreHorizontal, X } from "lucide-react-native";

import { Button } from "@/components/Button";
import { ProgressLine } from "@/components/ProgressLine";
import { Screen } from "@/components/Screen";
import { SingerDot } from "@/components/SingerDot";
import { Txt } from "@/components/Txt";
import { Fader } from "@/features/performance/Fader";
import { useBackingTrackAvailable } from "@/features/performance/hooks/useBackingTrackAvailable";
import { useLyricsFixes } from "@/features/performance/hooks/useLyricsFixes";
import { usePerformanceControlsLogic } from "@/features/performance/hooks/usePerformanceControlsLogic";
import { LyricsFixRow } from "@/features/performance/LyricsFixRow";
import { LyricsTiming } from "@/features/performance/LyricsTiming";
import { MoreSheet, useMoreView } from "@/features/performance/MoreSheet";
import { useQueue } from "@/hooks/api/useKaraokeQueue";
import { sessionWebSocketService } from "@/services/sessionWebSocketService";
import { usePreviewStore } from "@/stores/previewStore";
import { useSessionStore } from "@/stores/sessionStore";
import { useKaraokePlayerStore } from "@/stores/useKaraokePlayerStore";
import { formatTime } from "@/utils/formatters";

const TopBar: React.FC = () => {
  const router = useRouter();
  const displayCode = useSessionStore((state) => state.displayCode);
  const { data: queue, refetch } = useQueue(displayCode ?? undefined);
  const current = queue?.current;

  useEffect(
    () => sessionWebSocketService.on("queue_updated", () => void refetch()),
    [refetch],
  );

  return (
    <View style={styles.topBar}>
      <View style={[styles.fill, styles.nowPlaying]}>
        {current ? (
          <>
            <Txt variant="strong" numberOfLines={1} style={styles.shrink}>
              {current.song.title}
            </Txt>
            <SingerDot
              performerId={current.performerId}
              name={current.singer}
            />
            <Txt tone="dim" numberOfLines={1} style={styles.singer}>
              {current.singer}
            </Txt>
          </>
        ) : (
          <Txt tone="dim">Nothing playing yet</Txt>
        )}
      </View>
      <Button
        title="Close"
        icon={X}
        variant="quiet"
        compact
        onPress={() =>
          router.canGoBack() ? router.back() : router.replace("/")
        }
      />
    </View>
  );
};

/** Where the song is. Not a control: a stray thumb must not jump the song. */
const SongProgress: React.FC = () => {
  const currentTime = useKaraokePlayerStore((state) => state.currentTime);
  const duration = useKaraokePlayerStore((state) => state.duration);
  return (
    <View style={styles.progress}>
      <Txt variant="number" tone="dim" size={18}>
        {formatTime(currentTime)}
      </Txt>
      <View style={styles.fill}>
        <ProgressLine
          label="Song position"
          value={duration > 0 ? currentTime / duration : 0}
        />
      </View>
      <Txt variant="number" tone="dim" size={18}>
        {formatTime(duration)}
      </Txt>
    </View>
  );
};

/**
 * The singer's phone, held in one hand with the mic in the other. The two
 * faders get all the height that's left, and nothing appears or moves during a
 * song, so a thumb always finds what it found before.
 */
export const ControlsScreen: React.FC = () => {
  const {
    vocalVolume,
    backingVocalVolume,
    toggleVocalsVolume,
    toggleBackingVocalsVolume,
    setVocalVolume,
    setBackingVocalVolume,
  } = usePerformanceControlsLogic();
  const backingAvailable = useBackingTrackAvailable();
  const { songId, hasLyrics } = useLyricsFixes();
  const [moreView, setMoreView] = useMoreView();

  // The mic is on: this phone makes no sound of its own.
  useFocusEffect(useCallback(() => usePreviewStore.getState().stop(), []));

  return (
    <Screen bottomInset>
      {/* Scrolls only on a phone too short to fit it all. */}
      <ScrollView contentContainerStyle={styles.page} bounces={false}>
        <TopBar />
        <View style={styles.faders}>
          <Fader
            label="Original singer"
            volume={vocalVolume}
            onVolumeChange={setVocalVolume}
            onToggleMute={toggleVocalsVolume}
          />
          <Fader
            label="Backup singers"
            volume={backingVocalVolume}
            onVolumeChange={setBackingVocalVolume}
            onToggleMute={toggleBackingVocalsVolume}
            unavailableReason={
              backingAvailable
                ? undefined
                : "This song doesn't have a separate backup-singer track."
            }
          />
        </View>
        <LyricsTiming />
        {songId && hasLyrics && <LyricsFixRow songId={songId} />}
        <View style={styles.bottom}>
          <View style={styles.fill}>
            <SongProgress />
          </View>
          <Button
            title="More"
            icon={MoreHorizontal}
            variant="quiet"
            compact
            onPress={() => setMoreView("menu")}
          />
        </View>
      </ScrollView>
      <MoreSheet view={moreView} onViewChange={setMoreView} />
    </Screen>
  );
};

const styles = StyleSheet.create({
  fill: { flex: 1, minWidth: 0 },
  shrink: { flexShrink: 1 },
  page: { flexGrow: 1, gap: 10, paddingHorizontal: 12, paddingBottom: 8 },
  topBar: { flexDirection: "row", alignItems: "center", gap: 8 },
  nowPlaying: { flexDirection: "row", alignItems: "center", gap: 8 },
  // A long title gives way first.
  singer: { flexShrink: 0, maxWidth: "45%" },
  faders: { flexGrow: 1, minHeight: 250, flexDirection: "row", gap: 10 },
  bottom: { flexDirection: "row", alignItems: "center", gap: 8 },
  progress: { flexDirection: "row", alignItems: "center", gap: 10 },
});

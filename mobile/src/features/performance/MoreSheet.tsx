import React, { useState } from "react";
import { StyleSheet, View } from "react-native";
import { ClipboardPaste, Search } from "lucide-react-native";
import { useShallow } from "zustand/react/shallow";

import { Button } from "@/components/Button";
import { SheetPanel, SheetWindow } from "@/components/Sheet";
import { Slider } from "@/components/Slider";
import { Txt } from "@/components/Txt";
import { LyricsFetchDialog } from "@/features/lyrics/components/LyricsFetchDialog";
import { PasteLyricsPanel } from "@/features/lyrics/components/PasteLyricsPanel";
import { useLyricsFixes } from "@/features/performance/hooks/useLyricsFixes";
import { useKaraokePlayerStore } from "@/stores/useKaraokePlayerStore";
import {
  formatLyricsOffset,
  getLyricsSizeLabel,
  type LyricsSize,
} from "@/utils/performanceControls";

const SIZES: LyricsSize[] = ["small", "medium", "large"];

export type MoreView = "closed" | "menu" | "search" | "paste";

interface MoreSheetProps {
  view: MoreView;
  onViewChange: (view: MoreView) => void;
}

/** What a singer needs once a song rather than every line. */
export const MoreSheet: React.FC<MoreSheetProps> = ({ view, onViewChange }) => {
  const fixes = useLyricsFixes();
  const {
    lyricsOffset,
    lyricsSize,
    setLyricsSize,
    instrumentalVolume,
    setInstrumentalVolume,
  } = useKaraokePlayerStore(
    useShallow((state) => ({
      lyricsOffset: state.lyricsOffset,
      lyricsSize: state.lyricsSize,
      setLyricsSize: state.setLyricsSize,
      instrumentalVolume: state.instrumentalVolume,
      setInstrumentalVolume: state.setInstrumentalVolume,
    })),
  );
  const close = () => onViewChange("closed");

  const menu = (
    <SheetPanel onClose={close} title="More" closeLabel="Done">
      <View style={styles.group}>
        <Txt variant="label" tone="dim">
          Lyrics on screen
        </Txt>
        {fixes.canSaveOffset && (
          <Button
            title={`Keep ${formatLyricsOffset(lyricsOffset)} for this song`}
            busy={fixes.isSaving}
            onPress={fixes.saveOffset}
          />
        )}
        <Button
          title="Find different lyrics"
          icon={Search}
          variant="row"
          disabled={!fixes.song}
          onPress={() => onViewChange("search")}
        />
        <Button
          title="Paste lyrics"
          icon={ClipboardPaste}
          variant="row"
          disabled={!fixes.song}
          onPress={() => onViewChange("paste")}
        />
      </View>

      <View style={styles.group}>
        <Txt variant="label" tone="dim">
          Lyrics size
        </Txt>
        <View style={styles.sizes}>
          {SIZES.map((size) => (
            <Button
              key={size}
              title={getLyricsSizeLabel(size)}
              variant="row"
              selected={lyricsSize === size}
              onPress={() => setLyricsSize(size)}
              style={styles.size}
            />
          ))}
        </View>
      </View>

      <View style={styles.group}>
        <Txt variant="label" tone="dim">
          Music volume · {Math.round(instrumentalVolume * 100)}%
        </Txt>
        <Slider
          orientation="horizontal"
          label="Music volume"
          value={instrumentalVolume}
          onChange={setInstrumentalVolume}
        />
      </View>
    </SheetPanel>
  );

  return (
    <SheetWindow open={view !== "closed"} onClose={close}>
      {view === "search" && fixes.songForDialog ? (
        <LyricsFetchDialog
          onClose={close}
          song={fixes.songForDialog}
          isSaving={fixes.isSaving}
          onLyricsSelected={(lyrics) => fixes.applySearchResult(lyrics, close)}
        />
      ) : view === "paste" ? (
        <PasteLyricsPanel
          onClose={close}
          isSaving={fixes.isSaving}
          onLyricsConfirmed={(text) => fixes.applyPaste(text, close)}
        />
      ) : (
        menu
      )}
    </SheetWindow>
  );
};

/** The sheet's state, for whoever opens it. */
export const useMoreView = () => useState<MoreView>("closed");

const styles = StyleSheet.create({
  group: { gap: 8 },
  sizes: { flexDirection: "row", gap: 8 },
  size: { flex: 1, paddingHorizontal: 4 },
});

import React, { useRef, useState } from "react";
import { StyleSheet, View } from "react-native";
import { ChevronsUpDown } from "lucide-react-native";

import { Button } from "@/components/Button";
import { Txt } from "@/components/Txt";
import { useDrag } from "@/hooks/useDrag";
import { colors, radius, TOUCH } from "@/lib/theme";
import { useKaraokePlayerStore } from "@/stores/useKaraokePlayerStore";
import {
  describeLyricsOffset,
  formatLyricsOffset,
  LYRICS_OFFSET_STEP_MS,
} from "@/utils/performanceControls";

/** Pixels of drag per step: 10 px moves the lyrics a second. */
const DRAG_PX_PER_STEP = 5;

/**
 * Earlier and Later either side of the offset, for one step each. Dragging the
 * number up (earlier) or down (later) makes bigger moves.
 */
export const LyricsTiming: React.FC = () => {
  const offset = useKaraokePlayerStore((state) => state.lyricsOffset);
  const setOffset = useKaraokePlayerStore((state) => state.setLyricsOffset);
  const [dragging, setDragging] = useState(false);

  const start = useRef(0);
  const drag = useDrag({
    onStart: () => {
      start.current = offset;
      setDragging(true);
    },
    onMove: (_dx, dy) => {
      const steps = Math.round(-dy / DRAG_PX_PER_STEP);
      const next = start.current + steps * LYRICS_OFFSET_STEP_MS;
      if (next !== offset) setOffset(next);
    },
    onEnd: () => setDragging(false),
  });

  const earlier = () => setOffset(offset + LYRICS_OFFSET_STEP_MS);
  const later = () => setOffset(offset - LYRICS_OFFSET_STEP_MS);

  return (
    <View style={styles.panel}>
      <View style={styles.row}>
        <Txt
          tone="dim"
          numberOfLines={1}
          style={styles.fill}
          accessibilityLiveRegion="polite"
        >
          {describeLyricsOffset(offset)}
        </Txt>
        {/* Always there, so clearing the offset doesn't move the row. */}
        <Button
          title="Reset"
          variant="quiet"
          compact
          disabled={offset === 0}
          onPress={() => setOffset(0)}
        />
      </View>
      <View style={styles.row}>
        <Button
          title="Earlier"
          variant="outline"
          compact
          onPress={earlier}
          style={styles.fill}
        />
        <View
          {...drag}
          accessible
          accessibilityRole="adjustable"
          accessibilityLabel="Lyrics timing"
          accessibilityValue={{ text: describeLyricsOffset(offset) }}
          accessibilityActions={[{ name: "increment" }, { name: "decrement" }]}
          onAccessibilityAction={({ nativeEvent }) =>
            nativeEvent.actionName === "increment" ? earlier() : later()
          }
          style={[styles.readout, dragging && styles.dragging]}
        >
          <Txt variant="number" size={24}>
            {formatLyricsOffset(offset)}
          </Txt>
          <ChevronsUpDown size={16} color={colors.foregroundFaint} />
        </View>
        <Button
          title="Later"
          variant="outline"
          compact
          onPress={later}
          style={styles.fill}
        />
      </View>
    </View>
  );
};

const styles = StyleSheet.create({
  fill: { flex: 1 },
  panel: {
    gap: 4,
    padding: 10,
    paddingTop: 2,
    borderRadius: radius,
    borderWidth: 1,
    borderColor: colors.borderFaint,
    backgroundColor: colors.glass,
  },
  row: { flexDirection: "row", alignItems: "center", gap: 8 },
  readout: {
    flex: 1.2,
    height: TOUCH,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 4,
    borderRadius: radius,
    borderWidth: 1,
    borderColor: colors.borderFaint,
    backgroundColor: colors.surfaceSunk,
  },
  dragging: {
    borderColor: colors.primary,
    backgroundColor: colors.selectedFill,
  },
});

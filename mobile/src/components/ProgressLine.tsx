import React, { useState } from "react";
import { Pressable, StyleSheet, View } from "react-native";

import { colors, radius } from "@/lib/theme";

interface ProgressLineProps {
  /** 0 to 1. */
  value: number;
  /** Tapping the line jumps there; left out, it's only for looking at. */
  onSeek?: (value: number) => void;
  label?: string;
}

export const ProgressLine: React.FC<ProgressLineProps> = ({
  value,
  onSeek,
  label,
}) => {
  const [width, setWidth] = useState(0);
  const filled = Math.min(1, Math.max(0, value));
  return (
    <Pressable
      disabled={!onSeek}
      accessibilityRole="progressbar"
      accessibilityLabel={label}
      accessibilityValue={{ min: 0, max: 100, now: Math.round(filled * 100) }}
      onLayout={({ nativeEvent }) => setWidth(nativeEvent.layout.width)}
      onPress={({ nativeEvent }) =>
        width > 0 && onSeek?.(nativeEvent.locationX / width)
      }
      style={onSeek && styles.touch}
    >
      <View pointerEvents="none" style={styles.track}>
        <View style={[styles.fill, { width: `${filled * 100}%` }]} />
      </View>
    </Pressable>
  );
};

const styles = StyleSheet.create({
  touch: { paddingVertical: 14 },
  track: {
    height: 6,
    borderRadius: radius,
    backgroundColor: colors.surfaceHover,
    overflow: "hidden",
  },
  fill: { height: "100%", backgroundColor: colors.primary },
});

import React, { useRef, useState } from "react";
import {
  StyleSheet,
  View,
  type AccessibilityActionEvent,
  type StyleProp,
  type ViewStyle,
} from "react-native";

import { useDrag } from "@/hooks/useDrag";
import { colors, radius } from "@/lib/theme";

const STEPS = 20;
const STEP = 1 / STEPS;
/** To the nearest 5%, without the stray decimals of adding up 0.05s. */
const toStep = (level: number) => Math.round(level * STEPS) / STEPS;

interface SliderProps {
  /** 0 to 1. */
  value: number;
  onChange: (value: number) => void;
  orientation: "vertical" | "horizontal";
  label: string;
  style?: StyleProp<ViewStyle>;
}

/**
 * A level from 0 to 1 in 5% steps. A press anywhere in its box takes hold of
 * it, not only one on the handle, and nothing under it scrolls meanwhile.
 */
export const Slider: React.FC<SliderProps> = ({
  value,
  onChange,
  orientation,
  label,
  style,
}) => {
  const vertical = orientation === "vertical";
  const [length, setLength] = useState(0);
  const handle = vertical ? HANDLE_VERTICAL : HANDLE_HORIZONTAL;
  const travel = Math.max(1, length - handle);

  const start = useRef(0);
  const moveTo = (position: number) => {
    const along = (position - handle / 2) / travel;
    const level = Math.min(1, Math.max(0, vertical ? 1 - along : along));
    const next = toStep(level);
    if (next !== value) onChange(next);
  };
  const drag = useDrag({
    onStart: (x, y) => {
      start.current = vertical ? y : x;
      moveTo(start.current);
    },
    onMove: (dx, dy) => moveTo(start.current + (vertical ? dy : dx)),
  });

  const nudge = ({ nativeEvent }: AccessibilityActionEvent) => {
    const step = nativeEvent.actionName === "increment" ? STEP : -STEP;
    onChange(toStep(Math.min(1, Math.max(0, value + step))));
  };

  const offset = travel * value;

  return (
    <View
      {...drag}
      accessible
      accessibilityRole="adjustable"
      accessibilityLabel={label}
      accessibilityValue={{ min: 0, max: 100, now: Math.round(value * 100) }}
      accessibilityActions={[{ name: "increment" }, { name: "decrement" }]}
      onAccessibilityAction={nudge}
      onLayout={({ nativeEvent: { layout } }) =>
        setLength(vertical ? layout.height : layout.width)
      }
      style={[vertical ? styles.vertical : styles.horizontal, style]}
    >
      {/* Touches belong to the box, so their position is measured from it. */}
      <View pointerEvents="none" style={StyleSheet.absoluteFill}>
        <View style={vertical ? styles.trackVertical : styles.trackHorizontal}>
          <View
            style={[
              styles.fill,
              vertical
                ? { height: offset + handle / 2, width: "100%", bottom: 0 }
                : { width: offset + handle / 2, height: "100%", left: 0 },
            ]}
          />
        </View>
        <View
          style={[
            styles.handle,
            vertical
              ? [styles.handleVertical, { bottom: offset }]
              : [styles.handleHorizontal, { left: offset }],
          ]}
        >
          <View
            style={vertical ? styles.gripVertical : styles.gripHorizontal}
          />
        </View>
      </View>
    </View>
  );
};

/** The handle's size along the track: a thumb's worth when vertical. */
const HANDLE_VERTICAL = 44;
const HANDLE_HORIZONTAL = 30;

const styles = StyleSheet.create({
  vertical: { width: "100%", minHeight: 110 },
  horizontal: { height: 48, width: "100%" },
  trackVertical: {
    position: "absolute",
    top: 0,
    bottom: 0,
    alignSelf: "center",
    width: 14,
    borderRadius: radius,
    borderWidth: 1,
    borderColor: colors.borderFaint,
    backgroundColor: colors.surfaceSunk,
    overflow: "hidden",
  },
  trackHorizontal: {
    position: "absolute",
    left: 0,
    right: 0,
    top: 18,
    height: 12,
    borderRadius: radius,
    borderWidth: 1,
    borderColor: colors.borderFaint,
    backgroundColor: colors.surfaceSunk,
    overflow: "hidden",
  },
  fill: { position: "absolute", backgroundColor: colors.primary },
  handle: {
    position: "absolute",
    alignItems: "center",
    justifyContent: "center",
    borderRadius: radius,
    borderWidth: 1,
    borderColor: colors.secondary,
    backgroundColor: colors.surfaceRaised,
  },
  handleVertical: { height: HANDLE_VERTICAL, width: 80, alignSelf: "center" },
  handleHorizontal: { width: HANDLE_HORIZONTAL, height: 40, top: 4 },
  gripVertical: { width: 40, height: 3, backgroundColor: colors.secondary },
  gripHorizontal: { width: 3, height: 18, backgroundColor: colors.secondary },
});

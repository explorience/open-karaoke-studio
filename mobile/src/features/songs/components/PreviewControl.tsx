import React from "react";
import {
  ActivityIndicator,
  Pressable,
  StyleSheet,
  View,
  type StyleProp,
  type ViewStyle,
} from "react-native";
import { Pause, Play, X } from "lucide-react-native";

import { IconButton } from "@/components/Button";
import { ProgressLine } from "@/components/ProgressLine";
import { Txt } from "@/components/Txt";
import { colors, TOUCH } from "@/lib/theme";
import {
  usePreviewStore,
  type PreviewStatus,
  type PreviewTrack,
} from "@/stores/previewStore";
import { formatTime } from "@/utils/formatters";

/** What this track's preview is doing, or null when it isn't the one on. */
export const usePreviewStatus = (key: string | null): PreviewStatus | null =>
  usePreviewStore((state) =>
    key !== null && state.track?.key === key ? state.status : null,
  );

export const PreviewIcon: React.FC<{
  status: PreviewStatus | null;
  color?: string;
}> = ({ status, color = colors.primary }) =>
  status === "loading" ? (
    <ActivityIndicator size="small" color={color} />
  ) : status === "playing" ? (
    <Pause size={20} color={color} fill={color} />
  ) : (
    <Play size={20} color={color} fill={color} />
  );

/** A round play button for one track. */
export const PreviewButton: React.FC<{
  track: PreviewTrack;
  style?: StyleProp<ViewStyle>;
}> = ({ track, style }) => {
  const status = usePreviewStatus(track.key);
  const toggle = usePreviewStore((state) => state.toggle);
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${status === "playing" ? "Pause" : "Preview"} ${track.title}`}
      onPress={() => toggle(track)}
      style={({ pressed }) => [styles.round, pressed && styles.pressed, style]}
    >
      <PreviewIcon status={status} />
    </Pressable>
  );
};

/** The song sheet's preview: play button, position, and a line to jump along. */
export const PreviewControl: React.FC<{ track: PreviewTrack }> = ({
  track,
}) => {
  const isOn = usePreviewStore((state) => state.track?.key === track.key);
  const status = usePreviewStatus(track.key);
  const currentTime = usePreviewStore((state) =>
    isOn ? state.currentTime : 0,
  );
  const duration = usePreviewStore((state) => (isOn ? state.duration : 0));
  const seek = usePreviewStore((state) => state.seek);

  return (
    <View style={styles.row}>
      <PreviewButton track={track} />
      <View style={styles.fill}>
        {status === "error" ? (
          <Txt tone="error">The preview didn&apos;t load</Txt>
        ) : isOn ? (
          <ProgressLine
            label="Preview position"
            value={duration > 0 ? currentTime / duration : 0}
            onSeek={
              duration > 0 ? (value) => seek(value * duration) : undefined
            }
          />
        ) : (
          <Txt tone="dim">Listen on this phone</Txt>
        )}
      </View>
      {isOn && status !== "error" && (
        <Txt variant="number" tone="dim" size={16}>
          {formatTime(currentTime)}
        </Txt>
      )}
    </View>
  );
};

/** The bar under the add-song screens: what's previewing, pause, close. */
export const PreviewBar: React.FC = () => {
  const track = usePreviewStore((state) => state.track);
  const status = usePreviewStore((state) => state.status);
  const currentTime = usePreviewStore((state) => state.currentTime);
  const duration = usePreviewStore((state) => state.duration);
  const stop = usePreviewStore((state) => state.stop);
  if (!track) return null;

  return (
    <View style={styles.bar}>
      <View style={styles.row}>
        <PreviewButton track={track} />
        <View style={styles.fill}>
          <Txt variant="label" tone="primary">
            {status === "error" ? "Preview didn't load" : "Previewing"}
          </Txt>
          <Txt variant="strong" numberOfLines={1}>
            {[track.title, track.artist].filter(Boolean).join(" · ")}
          </Txt>
        </View>
        <Txt variant="number" tone="dim" size={16}>
          {formatTime(currentTime)}
        </Txt>
        <IconButton icon={X} label="Close preview" onPress={() => stop()} />
      </View>
      <ProgressLine value={duration > 0 ? currentTime / duration : 0} />
    </View>
  );
};

const styles = StyleSheet.create({
  round: {
    width: TOUCH,
    height: TOUCH,
    borderRadius: TOUCH / 2,
    alignItems: "center",
    justifyContent: "center",
    borderWidth: 1,
    borderColor: colors.primary,
    backgroundColor: colors.surfaceSunk,
  },
  pressed: { opacity: 0.6 },
  row: { flexDirection: "row", alignItems: "center", gap: 12 },
  fill: { flex: 1, minWidth: 0 },
  bar: {
    gap: 8,
    paddingTop: 8,
    paddingLeft: 12,
    borderTopWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.surface,
  },
});

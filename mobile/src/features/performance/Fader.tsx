import React from "react";
import { StyleSheet, View } from "react-native";
import { Volume2, VolumeX } from "lucide-react-native";

import { IconButton } from "@/components/Button";
import { Slider } from "@/components/Slider";
import { Txt } from "@/components/Txt";
import { colors, radius } from "@/lib/theme";

interface FaderProps {
  label: string;
  volume: number;
  onVolumeChange: (volume: number) => void;
  onToggleMute: () => void;
  /** Why the song has no such track, shown in the fader's place. */
  unavailableReason?: string;
}

/** One tall fader for a thumb, taking all the height its column has. */
export const Fader: React.FC<FaderProps> = ({
  label,
  volume,
  onVolumeChange,
  onToggleMute,
  unavailableReason,
}) => {
  if (unavailableReason) {
    return (
      <View style={[styles.panel, styles.unavailable]}>
        <Txt variant="strong" align="center">
          {label}
        </Txt>
        <Txt tone="dim" align="center">
          {unavailableReason}
        </Txt>
      </View>
    );
  }

  const muted = volume === 0;
  return (
    <View style={styles.panel}>
      <Txt variant="strong" align="center" numberOfLines={1}>
        {label}
      </Txt>
      <View style={styles.level}>
        <Txt variant="number" tone="accent" size={28} style={styles.percent}>
          {Math.round(volume * 100)}%
        </Txt>
        <IconButton
          icon={muted ? VolumeX : Volume2}
          label={`${muted ? "Unmute" : "Mute"} ${label}`}
          selected={muted}
          bordered
          onPress={onToggleMute}
        />
      </View>
      <Slider
        orientation="vertical"
        label={`${label} volume`}
        value={volume}
        onChange={onVolumeChange}
        style={styles.slider}
      />
    </View>
  );
};

const styles = StyleSheet.create({
  panel: {
    flex: 1,
    alignItems: "center",
    gap: 8,
    padding: 10,
    borderRadius: radius,
    borderWidth: 1,
    borderColor: colors.borderFaint,
    backgroundColor: colors.glass,
    // Spelled out: Android keeps the dashes when the style only goes away.
    borderStyle: "solid",
  },
  unavailable: {
    justifyContent: "center",
    borderStyle: "dashed",
    backgroundColor: "transparent",
  },
  level: { flexDirection: "row", alignItems: "center", gap: 8 },
  percent: { minWidth: 66, textAlign: "right" },
  slider: { flex: 1 },
});

import React from "react";
import { StyleSheet, View } from "react-native";

import { ProgressLine } from "@/components/ProgressLine";
import { Txt } from "@/components/Txt";
import type { TrackerRow } from "@/features/songs/processing/jobTimeline";
import {
  stepLabel,
  WAITING_LABEL,
} from "@/features/songs/processing/stepLabels";
import { useJobTracker } from "@/features/songs/processing/useJobTracker";
import { useSongs } from "@/hooks/api/useSongs";

function describe(row: TrackerRow | undefined): string {
  if (!row || row.phase === "waiting") {
    return row && row.ahead > 0
      ? `${WAITING_LABEL} · ${row.ahead} ahead`
      : WAITING_LABEL;
  }
  if (row.phase === "finished") return "Almost ready";
  return row.stepNumber
    ? `${stepLabel(row.step)} · step ${row.stepNumber} of ${row.stepCount}`
    : stepLabel(row.step);
}

/** How a song that was just added is coming along, under its row. */
export const SongProgress: React.FC<{ songId: string }> = ({ songId }) => {
  const row = useJobTracker().find((entry) => entry.songId === songId);
  const { useSong } = useSongs();
  const failed = useSong(songId).data?.status === "error";

  if (failed) {
    return (
      <Txt variant="small" tone="error" accessibilityLiveRegion="polite">
        Couldn&apos;t get this one ready
      </Txt>
    );
  }
  return (
    <View style={styles.stack} accessibilityLiveRegion="polite">
      <Txt variant="small" tone="accent">
        {describe(row)}
      </Txt>
      {row?.phase === "working" && (
        <ProgressLine
          value={row.progress / 100}
          label={`${stepLabel(row.step)}, ${row.progress}%`}
        />
      )}
    </View>
  );
};

const styles = StyleSheet.create({ stack: { gap: 6, paddingVertical: 4 } });

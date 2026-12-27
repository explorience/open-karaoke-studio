import React, { useState } from "react";
import { StyleSheet, View } from "react-native";

import { Button } from "@/components/Button";
import { Sheet } from "@/components/Sheet";
import { Txt } from "@/components/Txt";
import { useLyricsOptionActions } from "@/features/lyrics/hooks/useLyricsOptionActions";
import { useLyricsOptions } from "@/hooks/api/useLyricsOptions";
import { toast } from "@/lib/toast";
import {
  sessionWebSocketService,
  type LyricsOptionsMode,
} from "@/services/sessionWebSocketService";

/**
 * "Lyrics wrong?": Wrong words and Out of sync open the comparison on the TV,
 * where it's big enough to read against the singing. Next lyrics and the list
 * switch from here.
 */
export const LyricsFixRow: React.FC<{ songId: string }> = ({ songId }) => {
  const { data: options = [] } = useLyricsOptions(songId);
  const { pick, next, isSwitching } = useLyricsOptionActions(songId);
  const [choosing, setChoosing] = useState(false);

  const openOnTv = (mode: LyricsOptionsMode) => {
    sessionWebSocketService.openLyricsOptions(mode);
    toast("Opened on the TV: pick the lyrics there");
  };

  return (
    <View style={styles.stack}>
      <Txt variant="label" tone="dim">
        Lyrics wrong?
      </Txt>
      <View style={styles.row}>
        <Button
          title="Wrong words"
          variant="row"
          compact
          onPress={() => openOnTv("words")}
          style={styles.fill}
        />
        <Button
          title="Out of sync"
          variant="row"
          compact
          onPress={() => openOnTv("timing")}
          style={styles.fill}
        />
      </View>
      <View style={styles.row}>
        <Button
          title="Next lyrics"
          variant="row"
          compact
          busy={isSwitching}
          onPress={next}
          style={styles.fill}
        />
        {options.length > 1 && (
          <Button
            title="Choose lyrics"
            variant="row"
            compact
            disabled={isSwitching}
            onPress={() => setChoosing(true)}
            style={styles.fill}
          />
        )}
      </View>

      <Sheet
        open={choosing}
        onClose={() => setChoosing(false)}
        title="Choose lyrics"
      >
        {options.map((option) => (
          <Button
            key={option.id}
            title={
              option.kind === "plain"
                ? `${option.label} (no timing yet)`
                : option.label
            }
            variant="row"
            selected={option.isCurrent}
            onPress={() => {
              if (!option.isCurrent) pick(option, "dropdown");
              setChoosing(false);
            }}
          />
        ))}
      </Sheet>
    </View>
  );
};

const styles = StyleSheet.create({
  fill: { flex: 1 },
  stack: { gap: 6 },
  row: { flexDirection: "row", gap: 8 },
});

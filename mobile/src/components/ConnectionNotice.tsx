import React, { useEffect, useState } from "react";
import { ActivityIndicator, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { Txt } from "@/components/Txt";
import { colors, radius } from "@/lib/theme";
import { useConnectionStore } from "@/stores/connectionStore";

/** A reconnect quicker than this shows nothing. */
const SHOW_AFTER_MS = 1500;

/** "Reconnecting…" while the server can't be reached. */
export const ConnectionNotice: React.FC = () => {
  const unreachable = useConnectionStore(
    (state) => state.retryingRequests > 0 || state.sessionSocketDown,
  );
  return unreachable ? <DelayedNotice /> : null;
};

const DelayedNotice: React.FC = () => {
  const insets = useSafeAreaInsets();
  const [visible, setVisible] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setVisible(true), SHOW_AFTER_MS);
    return () => clearTimeout(timer);
  }, []);
  if (!visible) return null;

  return (
    <View
      pointerEvents="none"
      accessibilityLiveRegion="polite"
      style={[styles.place, { top: insets.top + 6 }]}
    >
      <View style={styles.badge}>
        <ActivityIndicator size="small" color={colors.secondary} />
        <Txt variant="small">Reconnecting…</Txt>
      </View>
    </View>
  );
};

const styles = StyleSheet.create({
  place: { position: "absolute", left: 0, right: 0, alignItems: "center" },
  badge: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    paddingHorizontal: 12,
    paddingVertical: 6,
    borderRadius: radius,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.surfaceRaised,
  },
});

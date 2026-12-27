import React from "react";
import { Pressable, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { Txt } from "@/components/Txt";
import { useToastStore } from "@/lib/toast";
import { colors, radius, TOUCH } from "@/lib/theme";

const edge = {
  plain: colors.secondary,
  success: colors.success,
  error: colors.destructive,
} as const;

/**
 * Shows the current toast at the top, clear of the keyboard and the thumb.
 * A sheet is its own window above the app, so each one draws this as well.
 */
export const Toaster: React.FC = () => {
  const toast = useToastStore((state) => state.current);
  const dismiss = useToastStore((state) => state.dismiss);
  const insets = useSafeAreaInsets();
  if (!toast) return null;

  return (
    <View
      pointerEvents="box-none"
      style={[styles.place, { top: insets.top + 8 }]}
    >
      <Pressable
        accessibilityRole="alert"
        accessibilityLiveRegion="polite"
        onPress={() => dismiss(toast.id)}
        style={[styles.toast, { borderLeftColor: edge[toast.kind] }]}
      >
        <Txt variant="strong" style={styles.message}>
          {toast.message}
        </Txt>
        {toast.action && (
          <Pressable
            accessibilityRole="button"
            onPress={() => {
              dismiss(toast.id);
              toast.action?.onClick();
            }}
            style={styles.action}
          >
            <Txt variant="strong" tone="accent">
              {toast.action.label}
            </Txt>
          </Pressable>
        )}
      </Pressable>
    </View>
  );
};

const styles = StyleSheet.create({
  place: { position: "absolute", left: 12, right: 12, alignItems: "center" },
  toast: {
    width: "100%",
    maxWidth: 520,
    minHeight: TOUCH,
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    paddingLeft: 14,
    paddingRight: 8,
    borderRadius: radius,
    borderWidth: 1,
    borderLeftWidth: 4,
    borderColor: colors.border,
    backgroundColor: colors.surfaceRaised,
    boxShadow: "0 6px 18px rgba(0, 0, 0, 0.6)",
  },
  message: { flex: 1, paddingVertical: 10 },
  action: {
    minHeight: TOUCH,
    justifyContent: "center",
    paddingHorizontal: 12,
  },
});

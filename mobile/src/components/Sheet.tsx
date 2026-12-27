import React, { useEffect, useRef } from "react";
import {
  KeyboardAvoidingView,
  Modal,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  View,
} from "react-native";
import {
  SafeAreaProvider,
  useSafeAreaInsets,
} from "react-native-safe-area-context";

import { useIsFocused } from "expo-router";

import { Button } from "@/components/Button";
import { Toaster } from "@/components/Toaster";
import { Txt } from "@/components/Txt";
import { colors } from "@/lib/theme";

interface SheetPanelProps {
  onClose: () => void;
  title?: string;
  closeLabel?: string;
  /** Stays put under the scrolling part. */
  footer?: React.ReactNode;
  children: React.ReactNode;
}

/** What a sheet looks like: title, close, a scrolling part, a footer. */
export const SheetPanel: React.FC<SheetPanelProps> = ({
  onClose,
  title,
  closeLabel = "Close",
  footer,
  children,
}) => {
  const insets = useSafeAreaInsets();
  return (
    <>
      <Pressable
        accessibilityLabel={closeLabel}
        style={[styles.backdrop, { minHeight: insets.top + 40 }]}
        onPress={onClose}
      />
      <View style={styles.panel}>
        <View style={styles.header}>
          <Txt variant="heading" style={styles.title} numberOfLines={2}>
            {title}
          </Txt>
          <Button
            title={closeLabel}
            variant="quiet"
            compact
            onPress={onClose}
          />
        </View>
        <ScrollView
          keyboardShouldPersistTaps="handled"
          contentContainerStyle={[
            styles.content,
            !footer && { paddingBottom: insets.bottom + 20 },
          ]}
        >
          {children}
        </ScrollView>
        {footer && (
          <View style={[styles.footer, { paddingBottom: insets.bottom + 14 }]}>
            {footer}
          </View>
        )}
      </View>
    </>
  );
};

interface SheetWindowProps {
  open: boolean;
  onClose: () => void;
  /** A SheetPanel. Swap it to move to another one: iOS can't open a second
   * window while the first is still closing. */
  children: React.ReactNode;
}

/**
 * The window a sheet slides up in, above everything else.
 *
 * It closes when its screen is left. Otherwise it would stay on top of the
 * controls when they open by themselves for this guest's song.
 */
export const SheetWindow: React.FC<SheetWindowProps> = ({
  open,
  onClose,
  children,
}) => {
  const focused = useIsFocused();
  const latestClose = useRef(onClose);
  useEffect(() => {
    latestClose.current = onClose;
  });
  useEffect(() => {
    if (open && !focused) latestClose.current();
  }, [open, focused]);

  return (
    <Modal
      visible={open && focused}
      transparent
      animationType="slide"
      statusBarTranslucent
      navigationBarTranslucent
      onRequestClose={onClose}
    >
      <SafeAreaProvider>
        <KeyboardAvoidingView
          behavior={Platform.OS === "ios" ? "padding" : "height"}
          style={styles.fill}
        >
          {children}
          <Toaster />
        </KeyboardAvoidingView>
      </SafeAreaProvider>
    </Modal>
  );
};

/** A panel from the bottom of the screen, as tall as what's in it. */
export const Sheet: React.FC<SheetPanelProps & { open: boolean }> = ({
  open,
  ...panel
}) => (
  <SheetWindow open={open} onClose={panel.onClose}>
    <SheetPanel {...panel} />
  </SheetWindow>
);

const styles = StyleSheet.create({
  fill: { flex: 1, justifyContent: "flex-end" },
  backdrop: { flexGrow: 1, flexShrink: 0, backgroundColor: colors.overlay },
  panel: {
    flexShrink: 1,
    borderTopWidth: 1,
    borderColor: colors.secondary,
    backgroundColor: colors.surface,
  },
  header: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    paddingLeft: 18,
    paddingRight: 8,
    paddingTop: 8,
  },
  title: { flex: 1 },
  content: { paddingHorizontal: 18, paddingTop: 8, gap: 14, paddingBottom: 14 },
  footer: {
    paddingHorizontal: 18,
    paddingTop: 12,
    gap: 10,
    borderTopWidth: 1,
    borderColor: colors.borderFaint,
  },
});

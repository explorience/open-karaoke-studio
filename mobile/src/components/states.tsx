import React from "react";
import { ActivityIndicator, StyleSheet, View } from "react-native";

import { Button } from "@/components/Button";
import { Txt } from "@/components/Txt";
import { colors } from "@/lib/theme";

export const Loading: React.FC<{ label?: string }> = ({ label }) => (
  <View style={styles.center} accessibilityRole="progressbar">
    <ActivityIndicator size="large" color={colors.primary} />
    {label && (
      <Txt tone="dim" align="center">
        {label}
      </Txt>
    )}
  </View>
);

export const Message: React.FC<{
  title?: string;
  text: string;
  onRetry?: () => void;
  children?: React.ReactNode;
}> = ({ title, text, onRetry, children }) => (
  <View style={styles.center}>
    {title && (
      <Txt variant="heading" align="center">
        {title}
      </Txt>
    )}
    <Txt tone="dim" align="center">
      {text}
    </Txt>
    {onRetry && (
      <Button title="Try again" variant="outline" onPress={onRetry} />
    )}
    {children}
  </View>
);

const styles = StyleSheet.create({
  center: {
    alignItems: "center",
    justifyContent: "center",
    gap: 14,
    paddingHorizontal: 24,
    paddingVertical: 36,
  },
});

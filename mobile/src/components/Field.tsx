import React from "react";
import {
  StyleSheet,
  TextInput,
  View,
  type TextInputInstance,
  type TextInputProps,
} from "react-native";
import type { LucideIcon } from "lucide-react-native";
import { X } from "lucide-react-native";

import { IconButton } from "@/components/Button";
import { colors, fonts, radius } from "@/lib/theme";

interface FieldProps extends TextInputProps {
  icon?: LucideIcon;
  /** Adds an ✕ while there's text. */
  onClear?: () => void;
  ref?: React.Ref<TextInputInstance>;
}

export const Field: React.FC<FieldProps> = ({
  icon: Icon,
  onClear,
  style,
  multiline,
  ref,
  ...rest
}) => (
  <View style={[styles.box, multiline && styles.multilineBox]}>
    {Icon && <Icon size={20} color={colors.foregroundDim} />}
    <TextInput
      ref={ref}
      placeholderTextColor={colors.foregroundFaint}
      selectionColor={colors.primary}
      cursorColor={colors.primary}
      keyboardAppearance="dark"
      maxFontSizeMultiplier={1.4}
      multiline={multiline}
      {...rest}
      style={[styles.input, multiline && styles.multiline, style]}
    />
    {onClear && !!rest.value && (
      <IconButton
        icon={X}
        label="Clear"
        onPress={onClear}
        style={styles.clear}
      />
    )}
  </View>
);

const styles = StyleSheet.create({
  box: {
    minHeight: 54,
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    paddingHorizontal: 14,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radius,
    backgroundColor: colors.surfaceSunk,
  },
  multilineBox: { alignItems: "stretch", paddingVertical: 6 },
  input: {
    flex: 1,
    minWidth: 0,
    paddingVertical: 10,
    fontFamily: fonts.bodyBold,
    fontSize: 18,
    color: colors.foreground,
  },
  multiline: {
    textAlignVertical: "top",
    fontFamily: fonts.body,
    fontSize: 16,
  },
  clear: { marginRight: -12 },
});

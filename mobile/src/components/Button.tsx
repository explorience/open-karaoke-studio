import React from "react";
import {
  ActivityIndicator,
  Pressable,
  StyleSheet,
  type StyleProp,
  type ViewStyle,
} from "react-native";
import type { LucideIcon } from "lucide-react-native";

import { Txt } from "@/components/Txt";
import { colors, fonts, glow, radius, TOUCH } from "@/lib/theme";

type Variant = "primary" | "outline" | "quiet" | "row";

const foreground: Record<Variant, string> = {
  primary: colors.primaryForeground,
  outline: colors.secondary,
  quiet: colors.foregroundDim,
  row: colors.foreground,
};

export interface ButtonProps {
  title: string;
  onPress: () => void;
  variant?: Variant;
  icon?: LucideIcon;
  /** Shows a spinner and stops presses. */
  busy?: boolean;
  disabled?: boolean;
  /** Pressed in, for a button that is one of a set. */
  selected?: boolean;
  compact?: boolean;
  accessibilityLabel?: string;
  style?: StyleProp<ViewStyle>;
}

/**
 * - primary: the one thing this screen is for
 * - outline: another thing to do here
 * - quiet: a way out, or something minor
 * - row: one of a list of choices, full width and left-aligned
 */
export const Button: React.FC<ButtonProps> = ({
  title,
  onPress,
  variant = "primary",
  icon: Icon,
  busy = false,
  disabled = false,
  selected,
  compact = false,
  accessibilityLabel,
  style,
}) => {
  const color = foreground[variant];
  const stopped = disabled || busy;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel ?? title}
      accessibilityState={{ disabled: stopped, busy, selected }}
      disabled={stopped}
      onPress={onPress}
      style={({ pressed }) => [
        styles.base,
        compact && styles.compact,
        styles[variant],
        selected && styles.selected,
        pressed && styles.pressed,
        disabled && styles.disabled,
        style,
      ]}
    >
      {busy ? (
        <ActivityIndicator size="small" color={color} />
      ) : (
        Icon && <Icon size={compact ? 18 : 20} color={color} />
      )}
      <Txt
        variant="strong"
        numberOfLines={2}
        style={[
          { color },
          variant === "primary" && styles.primaryText,
          compact && styles.compactText,
          variant === "row" && styles.rowText,
        ]}
      >
        {title}
      </Txt>
    </Pressable>
  );
};

interface IconButtonProps {
  icon: LucideIcon;
  label: string;
  onPress: () => void;
  selected?: boolean;
  disabled?: boolean;
  color?: string;
  bordered?: boolean;
  style?: StyleProp<ViewStyle>;
}

export const IconButton: React.FC<IconButtonProps> = ({
  icon: Icon,
  label,
  onPress,
  selected,
  disabled = false,
  color = colors.foregroundDim,
  bordered = false,
  style,
}) => (
  <Pressable
    accessibilityRole="button"
    accessibilityLabel={label}
    accessibilityState={{ selected, disabled }}
    disabled={disabled}
    onPress={onPress}
    style={({ pressed }) => [
      styles.icon,
      bordered && styles.row,
      selected && styles.selected,
      pressed && styles.pressed,
      disabled && styles.disabled,
      style,
    ]}
  >
    <Icon size={22} color={selected ? colors.foreground : color} />
  </Pressable>
);

const styles = StyleSheet.create({
  base: {
    minHeight: 52,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 10,
    paddingHorizontal: 18,
    paddingVertical: 8,
    borderRadius: radius,
    borderWidth: 1,
    borderColor: "transparent",
  },
  compact: { minHeight: 44, paddingHorizontal: 12, gap: 6 },
  primary: { backgroundColor: colors.primary, ...glow.primary },
  outline: { borderColor: colors.secondary },
  quiet: {},
  row: {
    borderColor: colors.borderFaint,
    backgroundColor: colors.glass,
  },
  selected: {
    borderColor: colors.primary,
    backgroundColor: colors.selectedFill,
  },
  pressed: { opacity: 0.65 },
  disabled: { opacity: 0.45 },
  icon: {
    width: TOUCH,
    height: TOUCH,
    alignItems: "center",
    justifyContent: "center",
    borderRadius: radius,
    borderWidth: 1,
    borderColor: "transparent",
  },
  primaryText: { fontFamily: fonts.display, fontSize: 16 },
  compactText: { fontSize: 16 },
  rowText: { fontSize: 18 },
});

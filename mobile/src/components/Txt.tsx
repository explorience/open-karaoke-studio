import React from "react";
import { StyleSheet, Text, type TextProps, type TextStyle } from "react-native";

import { colors, fonts } from "@/lib/theme";

type Variant = keyof typeof variants;
type Tone = "default" | "dim" | "faint" | "accent" | "primary" | "error";

const variants = StyleSheet.create({
  title: { fontFamily: fonts.display, fontSize: 26, lineHeight: 34 },
  heading: { fontFamily: fonts.display, fontSize: 18, lineHeight: 25 },
  /** A small capital line over a group. */
  label: {
    fontFamily: fonts.bodyBold,
    fontSize: 14,
    lineHeight: 18,
    letterSpacing: 1.1,
    textTransform: "uppercase",
  },
  body: { fontFamily: fonts.body, fontSize: 17, lineHeight: 23 },
  strong: { fontFamily: fonts.bodyBold, fontSize: 17, lineHeight: 23 },
  small: { fontFamily: fonts.body, fontSize: 15, lineHeight: 20 },
  number: { fontFamily: fonts.accent, fontSize: 20, lineHeight: 24 },
});

const tones: Record<Tone, string> = {
  default: colors.foreground,
  dim: colors.foregroundDim,
  faint: colors.foregroundFaint,
  accent: colors.accent,
  primary: colors.primary,
  error: "#ff8080",
};

export interface TxtProps extends TextProps {
  variant?: Variant;
  tone?: Tone;
  size?: number;
  align?: TextStyle["textAlign"];
}

/** Every piece of text in the app. Grows with the phone's text size, to 1.4×. */
export const Txt: React.FC<TxtProps> = ({
  variant = "body",
  tone = "default",
  size,
  align,
  style,
  ...rest
}) => (
  <Text
    maxFontSizeMultiplier={1.4}
    {...rest}
    style={[
      variants[variant],
      { color: tones[tone] },
      size !== undefined && {
        fontSize: size,
        lineHeight: Math.round(size * 1.3),
      },
      align && { textAlign: align },
      style,
    ]}
  />
);

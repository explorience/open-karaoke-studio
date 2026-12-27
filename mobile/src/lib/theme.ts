/**
 * The Cyberpunk theme, which is what guests see on the web app too. Colours
 * carry the same role names as `frontend/src/index.css`: use the role, not the
 * hue.
 */

export const colors = {
  background: "#07060d",
  foreground: "#e6f6ff",
  foregroundDim: "#b4bde0",
  foregroundFaint: "#6f7399",

  surfaceSunk: "#0b0918",
  surface: "#17142e",
  surfaceRaised: "#211d40",
  surfaceHover: "#2c2754",

  primary: "#ff2a6d",
  primaryForeground: "#07060d",
  secondary: "#05d9e8",
  secondaryForeground: "#07060d",
  accent: "#fcee0a",

  destructive: "#ff3b3b",
  success: "#39ff88",
  warning: "#ffe14d",

  border: "rgba(5, 217, 232, 0.45)",
  borderFaint: "rgba(5, 217, 232, 0.2)",
  glass: "rgba(5, 217, 232, 0.05)",
  selectedFill: "rgba(255, 42, 109, 0.15)",
  overlay: "rgba(0, 0, 0, 0.7)",
} as const;

/** One per thing (a singer, a song without a cover). Pick with `swatchIndex`. */
export const swatches = [
  "#05d9e8",
  "#ff2a6d",
  "#fcee0a",
  "#b07bff",
  "#39ff88",
  "#ff8a3d",
] as const;

export const fonts = {
  /** Headings and buttons. */
  display: "Orbitron_700Bold",
  body: "Rajdhani_500Medium",
  bodyBold: "Rajdhani_700Bold",
  /** Codes, times and levels. */
  accent: "ShareTechMono_400Regular",
} as const;

export const radius = 2;

/** The smallest a thing you tap may be. */
export const TOUCH = 48;

export const glow = {
  primary: { boxShadow: "0 0 14px rgba(255, 42, 109, 0.55)" },
} as const;

/** `#rrggbb` at an opacity. */
export function withAlpha(hex: string, alpha: number): string {
  const value = Math.round(alpha * 255)
    .toString(16)
    .padStart(2, "0");
  return `${hex}${value}`;
}

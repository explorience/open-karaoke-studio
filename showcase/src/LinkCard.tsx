import React from "react";
import { AbsoluteFill, Img, staticFile } from "remotion";
import { Backdrop, Overlay } from "./components/Backdrop";
import { color, font } from "./theme";

/**
 * The link-preview image (Open Graph) that LinkedIn, Slack and the rest show for the app's
 * address: the end card's bunny and name, standing still. 1200×630 is the shape they all crop
 * from; everything sits in the middle so a square thumbnail still shows the bunny and name.
 * Render with `pnpm run render:card`, which writes frontend/public/og-image.png.
 */
export const LINK_CARD_SIZE = { width: 1200, height: 630 } as const;

const PILLS = ["OPEN SOURCE", "SELF-HOSTED", "FREE"];

export const LinkCard: React.FC = () => (
  <AbsoluteFill>
    <Backdrop />
    <AbsoluteFill
      style={{ background: "radial-gradient(ellipse at 50% 42%, rgba(255,42,109,0.2), transparent 60%)" }}
    />
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center" }}>
      <Img
        src={staticFile("bunny.png")}
        style={{ width: 230, height: 230, filter: "drop-shadow(0 0 32px rgba(255,42,109,0.35))" }}
      />
      <div
        style={{
          marginTop: 6,
          fontFamily: font.display,
          fontSize: 58,
          color: color.magenta,
          textShadow: "0 0 32px rgba(255,42,109,0.6)",
          letterSpacing: 2,
        }}
      >
        OPEN KARAOKE STUDIO
      </div>
      <div
        style={{
          marginTop: 10,
          fontFamily: font.body,
          fontWeight: 700,
          fontSize: 36,
          color: color.ink,
          letterSpacing: 1,
        }}
      >
        Any song, turned into karaoke by AI
      </div>
      <div style={{ display: "flex", gap: 14, marginTop: 26 }}>
        {PILLS.map((p) => (
          <div
            key={p}
            style={{
              padding: "7px 16px",
              border: `2px solid ${color.magenta}`,
              background: color.sunk,
              fontFamily: font.mono,
              fontSize: 22,
              letterSpacing: 3,
              color: color.ink,
            }}
          >
            {p}
          </div>
        ))}
      </div>
    </AbsoluteFill>
    <Overlay />
  </AbsoluteFill>
);

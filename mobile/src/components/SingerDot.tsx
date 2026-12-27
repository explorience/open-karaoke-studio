import React from "react";
import { View } from "react-native";

import { singerSwatchKey, swatchIndex } from "@/lib/swatch";
import { swatches } from "@/lib/theme";

/** A singer's colour, the same one the TV gives them. */
export const SingerDot: React.FC<{
  performerId?: number | null;
  name: string;
  size?: number;
}> = ({ performerId, name, size = 10 }) => (
  <View
    style={{
      width: size,
      height: size,
      borderRadius: size / 2,
      backgroundColor:
        swatches[swatchIndex(singerSwatchKey(performerId, name))],
    }}
  />
);

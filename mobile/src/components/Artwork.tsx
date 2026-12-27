import React, { useState } from "react";
import { StyleSheet, View } from "react-native";
import { Image } from "expo-image";
import { Music, type LucideIcon } from "lucide-react-native";

import { swatchIndex } from "@/lib/swatch";
import { radius, swatches, withAlpha } from "@/lib/theme";
import { serverUrlFor } from "@/stores/serverStore";

interface ArtworkProps {
  /** A server path or a full address. Nothing shows the tile. */
  uri?: string | null;
  /** Picks the tile's colour; keep it the same for the same thing. */
  swatchKey: string;
  size: number;
  round?: boolean;
  icon?: LucideIcon;
}

/** A cover or portrait, on a coloured tile while it loads or when there's none. */
export const Artwork: React.FC<ArtworkProps> = ({
  uri,
  swatchKey,
  size,
  round = false,
  icon: Icon = Music,
}) => {
  const [failedUri, setFailedUri] = useState<string | null>(null);
  const color = swatches[swatchIndex(swatchKey)];
  const shape = {
    width: size,
    height: size,
    borderRadius: round ? size / 2 : radius,
  };
  return (
    <View
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
      style={[styles.tile, shape, { backgroundColor: withAlpha(color, 0.2) }]}
    >
      <Icon size={size * 0.42} color={color} />
      {uri && uri !== failedUri && (
        <Image
          source={{ uri: serverUrlFor(uri) }}
          contentFit="cover"
          transition={120}
          recyclingKey={uri}
          onError={() => setFailedUri(uri)}
          style={StyleSheet.absoluteFill}
        />
      )}
    </View>
  );
};

const styles = StyleSheet.create({
  tile: { alignItems: "center", justifyContent: "center", overflow: "hidden" },
});

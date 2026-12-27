import React, { useCallback } from "react";
import { View } from "react-native";
import { Stack, useFocusEffect } from "expo-router";

import { PreviewBar } from "@/features/songs/components/PreviewControl";
import { AddSongProvider } from "@/features/songs/add/AddSongProvider";
import { colors } from "@/lib/theme";
import { usePreviewStore } from "@/stores/previewStore";

// Opening an artist from the songbook still has the search behind it.
export const unstable_settings = { anchor: "index" };

export default function AddLayout() {
  // Previews carry on between these screens and end on leaving them.
  useFocusEffect(
    useCallback(() => () => usePreviewStore.getState().stop(), []),
  );

  return (
    <AddSongProvider>
      <View style={{ flex: 1 }}>
        <Stack
          screenOptions={{
            headerShown: false,
            contentStyle: { backgroundColor: colors.background },
          }}
        />
        <PreviewBar />
      </View>
    </AddSongProvider>
  );
}

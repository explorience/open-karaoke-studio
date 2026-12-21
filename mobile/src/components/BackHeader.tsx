import React from "react";
import { StyleSheet, View } from "react-native";
import { ChevronLeft } from "lucide-react-native";
import { useRouter, type Href } from "expo-router";

import { IconButton } from "@/components/Button";
import { Txt } from "@/components/Txt";
import { colors } from "@/lib/theme";

/** Back arrow and the page's name. */
export const BackHeader: React.FC<{
  title: string;
  /** Where back goes when this page was opened from nowhere. */
  fallback: Href;
}> = ({ title, fallback }) => {
  const router = useRouter();
  return (
    <View style={styles.row}>
      <IconButton
        icon={ChevronLeft}
        label="Back"
        color={colors.foreground}
        onPress={() =>
          router.canGoBack() ? router.back() : router.replace(fallback)
        }
      />
      <Txt variant="heading" numberOfLines={1} style={styles.title}>
        {title}
      </Txt>
    </View>
  );
};

const styles = StyleSheet.create({
  row: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    paddingLeft: 4,
    paddingRight: 16,
    paddingBottom: 6,
  },
  title: { flex: 1 },
});

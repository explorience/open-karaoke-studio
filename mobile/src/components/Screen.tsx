import React from "react";
import { StyleSheet, View, type StyleProp, type ViewStyle } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import Svg, { Defs, RadialGradient, Rect, Stop } from "react-native-svg";

import { colors } from "@/lib/theme";

interface ScreenProps {
  children: React.ReactNode;
  /** Off for a screen inside the tabs, whose bar already clears the bottom. */
  bottomInset?: boolean;
  style?: StyleProp<ViewStyle>;
}

/** The page behind every screen: near-black with a violet light at the top. */
export const Screen: React.FC<ScreenProps> = ({
  children,
  bottomInset = false,
  style,
}) => {
  const insets = useSafeAreaInsets();
  return (
    <View style={styles.page}>
      <Svg pointerEvents="none" style={StyleSheet.absoluteFill}>
        <Defs>
          <RadialGradient id="light" cx="50%" cy="0%" rx="90%" ry="55%">
            <Stop offset="0" stopColor="#7a04eb" stopOpacity={0.28} />
            <Stop offset="1" stopColor="#7a04eb" stopOpacity={0} />
          </RadialGradient>
        </Defs>
        <Rect width="100%" height="100%" fill="url(#light)" />
      </Svg>
      <View
        style={[
          styles.content,
          {
            paddingTop: insets.top,
            paddingBottom: bottomInset ? insets.bottom : 0,
          },
          style,
        ]}
      >
        {children}
      </View>
    </View>
  );
};

const styles = StyleSheet.create({
  page: { flex: 1, backgroundColor: colors.background },
  // A tablet gets the phone's column rather than rows a foot wide.
  content: { flex: 1, width: "100%", maxWidth: 640, alignSelf: "center" },
});

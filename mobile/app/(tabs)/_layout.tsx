import React, { useEffect, useState } from "react";
import { useNavigation, useRouter } from "expo-router";
import { Tabs } from "expo-router/js-tabs";
import { BookOpen, Plus, SlidersVertical } from "lucide-react-native";

import { usePhonePresence } from "@/features/session/hooks/usePhonePresence";
import { colors, fonts } from "@/lib/theme";
import { useSessionStore } from "@/stores/sessionStore";

/**
 * True once the tabs have finished appearing after joining or launch. Changing
 * tab by itself before that crashes Android ("Unable to find parentView").
 */
function useHasAppeared(): boolean {
  const navigation = useNavigation();
  const [appeared, setAppeared] = useState(false);
  useEffect(
    () =>
      // Native stack events aren't in the general navigation type.
      navigation.addListener("transitionEnd" as "focus", () =>
        setAppeared(true),
      ),
    [navigation],
  );
  return appeared;
}

export default function TabsLayout() {
  const router = useRouter();
  const hasAppeared = useHasAppeared();
  usePhonePresence(hasAppeared);

  // Someone trying the live demo goes straight to adding a song: the stage's
  // guided tour is waiting for one.
  useEffect(() => {
    if (hasAppeared && useSessionStore.getState().sessionInfo?.is_demo) {
      router.navigate("/add");
    }
  }, [router, hasAppeared]);

  return (
    <Tabs
      backBehavior="history"
      screenOptions={{
        headerShown: false,
        tabBarActiveTintColor: colors.primary,
        tabBarInactiveTintColor: colors.foregroundDim,
        tabBarHideOnKeyboard: true,
        tabBarLabelStyle: { fontFamily: fonts.bodyBold, fontSize: 14 },
        tabBarStyle: {
          backgroundColor: colors.surfaceSunk,
          borderTopColor: colors.border,
        },
        sceneStyle: { backgroundColor: colors.background },
      }}
    >
      <Tabs.Screen
        name="(songbook)"
        options={{
          title: "Songbook",
          tabBarIcon: ({ color }) => <BookOpen size={24} color={color} />,
        }}
      />
      <Tabs.Screen
        name="add"
        options={{
          title: "Add a song",
          tabBarIcon: ({ color }) => <Plus size={26} color={color} />,
        }}
      />
      <Tabs.Screen
        name="controls"
        options={{
          title: "Controls",
          tabBarIcon: ({ color }) => (
            <SlidersVertical size={24} color={color} />
          ),
          // The faders need the height; the screen has its own Close.
          tabBarStyle: { display: "none" },
        }}
      />
    </Tabs>
  );
}

import React, { useEffect } from "react";
import { LogBox, View } from "react-native";
import { SplashScreen, Stack } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useFonts } from "expo-font";
import { Orbitron_700Bold } from "@expo-google-fonts/orbitron/700Bold";
import { Rajdhani_500Medium } from "@expo-google-fonts/rajdhani/500Medium";
import { Rajdhani_700Bold } from "@expo-google-fonts/rajdhani/700Bold";
import { ShareTechMono_400Regular } from "@expo-google-fonts/share-tech-mono/400Regular";
import { QueryClientProvider } from "@tanstack/react-query";

import { ConnectionNotice } from "@/components/ConnectionNotice";
import { Toaster } from "@/components/Toaster";
import { useLyricsSessionSync } from "@/features/lyrics/hooks/useLyricsSessionSync";
import { RecoveringScreen } from "@/features/session/components/RecoveringScreen";
import { useSessionConnection } from "@/features/session/hooks/useSessionConnection";
import { useJobsSync } from "@/hooks/useJobsSync";
import { queryClient } from "@/lib/queryClient";
import { colors } from "@/lib/theme";
import { useSessionStore } from "@/stores/sessionStore";

void SplashScreen.preventAutoHideAsync();

// The sockets log a lost connection as an error, but "Reconnecting…" already
// says so: no developer banner over the tabs each time the Wi-Fi drops.
LogBox.ignoreLogs([/WebSocket connection error/]);

/** Everything that listens for as long as the app is open. */
const SessionListeners: React.FC = () => {
  useSessionConnection();
  useJobsSync();
  useLyricsSessionSync();
  return null;
};

const App: React.FC = () => {
  const sessionId = useSessionStore((state) => state.sessionId);
  const isRecovering = useSessionStore((state) => state.isRecovering);
  const recoveryFailed = useSessionStore((state) => state.recoveryFailed);
  const recoverSession = useSessionStore((state) => state.recoverSession);

  useEffect(() => {
    void recoverSession();
  }, [recoverSession]);

  // One session's songs, queue and lyrics never show in the next one.
  useEffect(() => () => queryClient.clear(), [sessionId]);

  const inSession = sessionId !== null;
  const lookingUp = !inSession && (isRecovering || recoveryFailed);

  return (
    <View style={{ flex: 1, backgroundColor: colors.background }}>
      <StatusBar style="light" />
      <Stack
        screenOptions={{
          headerShown: false,
          animation: "fade",
          contentStyle: { backgroundColor: colors.background },
        }}
      >
        <Stack.Protected guard={inSession}>
          <Stack.Screen name="(tabs)" />
        </Stack.Protected>
        <Stack.Protected guard={!inSession}>
          <Stack.Screen name="join" />
        </Stack.Protected>
      </Stack>
      {lookingUp && (
        <View style={{ position: "absolute", inset: 0 }}>
          <RecoveringScreen />
        </View>
      )}
      <SessionListeners />
      <ConnectionNotice />
      <Toaster />
    </View>
  );
};

export default function RootLayout() {
  const [loaded, error] = useFonts({
    Orbitron_700Bold,
    Rajdhani_500Medium,
    Rajdhani_700Bold,
    ShareTechMono_400Regular,
  });
  const ready = loaded || error !== null;

  useEffect(() => {
    if (ready) void SplashScreen.hideAsync();
  }, [ready]);

  if (!ready) return null;
  return (
    <QueryClientProvider client={queryClient}>
      <App />
    </QueryClientProvider>
  );
}

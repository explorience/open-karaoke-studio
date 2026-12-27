import React from "react";
import { StyleSheet } from "react-native";

import { Button } from "@/components/Button";
import { Screen } from "@/components/Screen";
import { Loading, Message } from "@/components/states";
import { useSessionStore } from "@/stores/sessionStore";

/** On launch, while the session this phone was in is looked up. */
export const RecoveringScreen: React.FC = () => {
  const recoveryFailed = useSessionStore((state) => state.recoveryFailed);
  const recoverSession = useSessionStore((state) => state.recoverSession);
  const clearSession = useSessionStore((state) => state.clearSession);

  return (
    <Screen bottomInset style={styles.middle}>
      {recoveryFailed ? (
        <Message
          title="Can't reach the karaoke"
          text="Check your phone is on the same Wi-Fi as the TV."
          onRetry={() => void recoverSession()}
        >
          <Button
            title="Join another session"
            variant="quiet"
            onPress={clearSession}
          />
        </Message>
      ) : (
        <Loading label="Getting you back in…" />
      )}
    </Screen>
  );
};

const styles = StyleSheet.create({ middle: { justifyContent: "center" } });

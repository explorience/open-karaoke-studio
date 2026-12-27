import React, { useRef, useState } from "react";
import {
  KeyboardAvoidingView,
  ScrollView,
  StyleSheet,
  View,
  type TextInputInstance,
} from "react-native";
import { QrCode } from "lucide-react-native";

import { Button } from "@/components/Button";
import { Field } from "@/components/Field";
import { Screen } from "@/components/Screen";
import { Txt } from "@/components/Txt";
import { QrScanner } from "@/features/session/components/QrScanner";
import { SessionCodeInput } from "@/features/session/components/SessionCodeInput";
import { normalizeServerUrl, SESSION_CODE_LENGTH } from "@/lib/serverAddress";
import { storage } from "@/lib/storage";
import { colors, radius } from "@/lib/theme";
import { useServerStore } from "@/stores/serverStore";
import { JoinRefusedError, useSessionStore } from "@/stores/sessionStore";

const NAME_STORAGE_KEY = "karaoke-display-name";
const NAME_MAX_LENGTH = 50;

function describeFailure(error: unknown): string {
  if (!(error instanceof JoinRefusedError)) {
    return "Couldn't reach the karaoke. Check your phone is on the same Wi-Fi as the TV.";
  }
  if (error.status === 429) {
    return "Too many tries. Wait a minute, then try again.";
  }
  return "Couldn't join. Check the code on the TV and try again.";
}

/** The way in: scan the TV's code, or type its 4 letters, and give a name. */
export const JoinScreen: React.FC = () => {
  const savedServer = useServerStore((state) => state.serverUrl);
  const isConnecting = useSessionStore((state) => state.isConnecting);
  const joinSession = useSessionStore((state) => state.joinSession);

  const [code, setCode] = useState("");
  const [name, setName] = useState(() => storage.get(NAME_STORAGE_KEY) ?? "");
  const [server, setServer] = useState(savedServer ?? "");
  const [editingServer, setEditingServer] = useState(!savedServer);
  const [scanning, setScanning] = useState(false);
  /** Came from the TV's QR code, so only a name is missing. */
  const [scanned, setScanned] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const nameInput = useRef<TextInputInstance>(null);
  const serverInput = useRef<TextInputInstance>(null);

  const join = async (address: string, joinCode: string, singer: string) => {
    setProblem(null);
    try {
      await joinSession(address, joinCode, singer);
      storage.set(NAME_STORAGE_KEY, singer);
    } catch (error) {
      setProblem(describeFailure(error));
    }
  };

  const submit = () => {
    const singer = name.trim();
    if (code.length !== SESSION_CODE_LENGTH) {
      setProblem("Type the 4 letters shown on the TV.");
      return;
    }
    if (!singer) {
      nameInput.current?.focus();
      return;
    }
    const address = normalizeServerUrl(server);
    if (!address) {
      setEditingServer(true);
      setProblem(
        server.trim()
          ? "That address doesn't look right."
          : "Scan the code on the TV, or type the karaoke's address.",
      );
      setTimeout(() => serverInput.current?.focus(), 50);
      return;
    }
    void join(address, code, singer);
  };

  const handleScanned = (address: string, scannedCode: string) => {
    setScanning(false);
    setScanned(true);
    setServer(address);
    setCode(scannedCode);
    setEditingServer(false);
    setProblem(null);
    // A name from last time goes straight in, as on the web.
    const remembered = name.trim();
    if (remembered) void join(address, scannedCode, remembered);
    else setTimeout(() => nameInput.current?.focus(), 400);
  };

  return (
    <Screen bottomInset>
      <KeyboardAvoidingView behavior="padding" style={styles.fill}>
        <ScrollView
          keyboardShouldPersistTaps="handled"
          contentContainerStyle={styles.content}
        >
          <Txt variant="heading" tone="primary">
            Open Karaoke Studio
          </Txt>

          {scanned ? (
            <View style={styles.scanned}>
              <Txt tone="dim">You&apos;re joining</Txt>
              <Txt
                variant="number"
                tone="accent"
                size={76}
                style={styles.scannedCode}
              >
                {code}
              </Txt>
              <Txt tone="dim">the karaoke on the TV</Txt>
            </View>
          ) : (
            <>
              <View style={styles.intro}>
                <Txt variant="title">Join the karaoke</Txt>
                <Txt tone="dim">
                  Scan the code on the TV, or type its 4 letters.
                </Txt>
              </View>
              <Button
                title="Scan the code on the TV"
                icon={QrCode}
                variant={code ? "outline" : "primary"}
                onPress={() => setScanning(true)}
              />
            </>
          )}

          <View style={styles.card}>
            {!scanned && (
              <View style={styles.group}>
                <Txt variant="strong">Code from the TV</Txt>
                <SessionCodeInput
                  value={code}
                  onChange={(next) => {
                    setCode(next);
                    setProblem(null);
                  }}
                  onComplete={() => nameInput.current?.focus()}
                />
              </View>
            )}

            <View style={styles.group}>
              <Txt variant="strong">What should we call you?</Txt>
              <Field
                ref={nameInput}
                accessibilityLabel="Your name"
                value={name}
                onChangeText={setName}
                placeholder="Your name"
                maxLength={NAME_MAX_LENGTH}
                autoCapitalize="words"
                autoComplete="nickname"
                autoCorrect={false}
                returnKeyType="go"
                onSubmitEditing={submit}
              />
              <Txt variant="small" tone="dim">
                It shows on the TV when it&apos;s your turn.
              </Txt>
            </View>

            {!scanned && editingServer && (
              <View style={styles.group}>
                <Txt variant="strong">Karaoke address</Txt>
                <Field
                  ref={serverInput}
                  accessibilityLabel="Karaoke address"
                  value={server}
                  onChangeText={setServer}
                  placeholder="karaoke.example.com"
                  autoCapitalize="none"
                  autoCorrect={false}
                  keyboardType="url"
                  returnKeyType="go"
                  onSubmitEditing={submit}
                />
                <Txt variant="small" tone="dim">
                  Scanning the code on the TV fills this in for you.
                </Txt>
              </View>
            )}

            {problem && (
              <View style={styles.problem} accessibilityLiveRegion="polite">
                <Txt>{problem}</Txt>
              </View>
            )}

            <Button
              title={isConnecting ? "Joining…" : "Join"}
              busy={isConnecting}
              onPress={submit}
            />
          </View>

          {scanned ? (
            <Button
              title="Wrong session? Type the code instead"
              variant="quiet"
              onPress={() => {
                setScanned(false);
                setCode("");
                setProblem(null);
              }}
            />
          ) : (
            !editingServer && (
              <Button
                title={`${server.replace(/^https?:\/\//, "")} · Change address`}
                accessibilityLabel="Change the karaoke's address"
                variant="quiet"
                compact
                onPress={() => setEditingServer(true)}
              />
            )
          )}
        </ScrollView>
      </KeyboardAvoidingView>

      <QrScanner
        open={scanning}
        onClose={() => setScanning(false)}
        onScanned={handleScanned}
      />
    </Screen>
  );
};

const styles = StyleSheet.create({
  fill: { flex: 1 },
  content: { flexGrow: 1, padding: 20, gap: 22 },
  intro: { gap: 6, marginTop: 14 },
  scanned: { alignItems: "center", paddingVertical: 24 },
  scannedCode: { letterSpacing: 10, marginRight: -10 },
  card: {
    gap: 20,
    padding: 18,
    borderRadius: radius,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.surface,
  },
  group: { gap: 8 },
  problem: {
    padding: 12,
    borderLeftWidth: 4,
    borderColor: colors.destructive,
    backgroundColor: "rgba(255, 59, 59, 0.12)",
  },
});

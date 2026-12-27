import React, { useRef, useState } from "react";
import { Linking, Modal, StyleSheet, View } from "react-native";
import { CameraView, useCameraPermissions } from "expo-camera";
import {
  SafeAreaProvider,
  useSafeAreaInsets,
} from "react-native-safe-area-context";

import { Button } from "@/components/Button";
import { Loading, Message } from "@/components/states";
import { Txt } from "@/components/Txt";
import { parseScannedCode } from "@/lib/serverAddress";
import { colors } from "@/lib/theme";

interface QrScannerProps {
  open: boolean;
  onClose: () => void;
  onScanned: (serverUrl: string, code: string) => void;
}

/** The camera, looking for the TV's QR code. */
export const QrScanner: React.FC<QrScannerProps> = ({ open, ...rest }) => (
  <Modal
    visible={open}
    animationType="fade"
    statusBarTranslucent
    navigationBarTranslucent
    onRequestClose={rest.onClose}
  >
    <SafeAreaProvider style={styles.page}>
      {open && <ScannerBody {...rest} />}
    </SafeAreaProvider>
  </Modal>
);

const ScannerBody: React.FC<Omit<QrScannerProps, "open">> = ({
  onClose,
  onScanned,
}) => {
  const insets = useSafeAreaInsets();
  const [permission, requestPermission] = useCameraPermissions();
  const [problem, setProblem] = useState<string | null>(null);
  // The camera reports the same code many times a second.
  const done = useRef(false);

  const read = (data: string) => {
    if (done.current) return;
    const result = parseScannedCode(data);
    if (result.kind === "join") {
      done.current = true;
      onScanned(result.serverUrl, result.code);
    } else if (result.kind === "unreachable") {
      setProblem(
        "The TV's browser is open on “localhost”, which only works on that computer. Open the stage at the computer's network address, then scan again.",
      );
    } else {
      setProblem("That isn't the karaoke code. Point at the one on the TV.");
    }
  };

  return (
    <View
      style={[
        styles.body,
        { paddingTop: insets.top + 12, paddingBottom: insets.bottom + 16 },
      ]}
    >
      {permission?.granted && (
        <CameraView
          style={StyleSheet.absoluteFill}
          facing="back"
          barcodeScannerSettings={{ barcodeTypes: ["qr"] }}
          onBarcodeScanned={({ data }) => read(data)}
        />
      )}

      {!permission ? (
        <Loading />
      ) : permission.granted ? (
        <View style={styles.hint}>
          <Txt variant="heading" align="center">
            Point at the code on the TV
          </Txt>
          {problem && (
            <Txt align="center" accessibilityLiveRegion="polite">
              {problem}
            </Txt>
          )}
        </View>
      ) : (
        <Message
          title="Camera needed"
          text="To scan the code, let the app use the camera. You can also type the 4 letters instead."
        >
          <Button
            title={permission.canAskAgain ? "Allow camera" : "Open settings"}
            onPress={() =>
              void (permission.canAskAgain
                ? requestPermission()
                : Linking.openSettings())
            }
          />
        </Message>
      )}

      <View style={styles.spacer} />
      <Button
        title="Type the code instead"
        variant="outline"
        onPress={onClose}
        style={styles.close}
      />
    </View>
  );
};

const styles = StyleSheet.create({
  page: { flex: 1, backgroundColor: colors.background },
  body: { flex: 1, paddingHorizontal: 16 },
  hint: { gap: 8, padding: 14, backgroundColor: colors.overlay },
  spacer: { flex: 1 },
  close: { backgroundColor: colors.background },
});

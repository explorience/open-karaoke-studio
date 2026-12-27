import React, { useRef, useState } from "react";
import {
  StyleSheet,
  TextInput,
  View,
  type TextInputInstance,
} from "react-native";

import { Txt } from "@/components/Txt";
import { cleanSessionCode, SESSION_CODE_LENGTH } from "@/lib/serverAddress";
import { colors, radius } from "@/lib/theme";

interface SessionCodeInputProps {
  value: string;
  onChange: (code: string) => void;
  /** The last letter went in. */
  onComplete: () => void;
}

/**
 * The 4-letter code, one box per letter. One invisible text field lies over
 * the boxes, so typing, deleting and pasting are the phone's own.
 */
export const SessionCodeInput: React.FC<SessionCodeInputProps> = ({
  value,
  onChange,
  onComplete,
}) => {
  const input = useRef<TextInputInstance>(null);
  const [focused, setFocused] = useState(false);

  const change = (text: string) => {
    const code = cleanSessionCode(text);
    onChange(code);
    if (code.length === SESSION_CODE_LENGTH && value !== code) onComplete();
  };

  return (
    <View style={styles.row}>
      {Array.from({ length: SESSION_CODE_LENGTH }, (_, index) => {
        const active =
          focused && index === Math.min(value.length, SESSION_CODE_LENGTH - 1);
        return (
          <View key={index} style={[styles.box, active && styles.activeBox]}>
            <Txt variant="number" tone="accent" size={44}>
              {value[index] ?? ""}
            </Txt>
          </View>
        );
      })}
      <TextInput
        ref={input}
        accessibilityLabel="Code from the TV"
        value={value}
        onChangeText={change}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        autoCapitalize="characters"
        autoCorrect={false}
        autoComplete="off"
        spellCheck={false}
        keyboardAppearance="dark"
        returnKeyType="next"
        onSubmitEditing={onComplete}
        submitBehavior="submit"
        caretHidden
        contextMenuHidden={false}
        style={styles.input}
      />
    </View>
  );
};

const styles = StyleSheet.create({
  row: { flexDirection: "row", gap: 10 },
  box: {
    flex: 1,
    height: 72,
    alignItems: "center",
    justifyContent: "center",
    borderRadius: radius,
    borderWidth: 2,
    borderColor: colors.border,
    backgroundColor: colors.surfaceSunk,
  },
  activeBox: { borderColor: colors.primary },
  input: {
    ...StyleSheet.absoluteFill,
    color: "transparent",
    fontSize: 44,
    // Kept just visible: iOS ignores touches on a fully transparent field.
    opacity: 0.02,
  },
});

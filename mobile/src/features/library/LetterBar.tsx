import React, { useRef, useState } from "react";
import { StyleSheet, View } from "react-native";

import { Txt } from "@/components/Txt";
import { useDrag } from "@/hooks/useDrag";
import { colors } from "@/lib/theme";

interface LetterBarProps {
  letters: string[];
  onLetter: (letter: string) => void;
}

/** A–Z down the right edge: tap a letter, or slide along them. */
export const LetterBar: React.FC<LetterBarProps> = ({ letters, onLetter }) => {
  const [height, setHeight] = useState(0);
  const start = useRef(0);
  const last = useRef("");
  const pick = (y: number) => {
    if (height === 0) return;
    const index = Math.floor((y / height) * letters.length);
    const letter = letters[Math.min(letters.length - 1, Math.max(0, index))];
    if (letter && letter !== last.current) {
      last.current = letter;
      onLetter(letter);
    }
  };
  const drag = useDrag({
    onStart: (_x, y) => {
      last.current = "";
      start.current = y;
      pick(y);
    },
    onMove: (_dx, dy) => pick(start.current + dy),
  });

  return (
    <View
      {...drag}
      // A screen reader goes through the list itself.
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
      onLayout={({ nativeEvent }) => setHeight(nativeEvent.layout.height)}
      style={styles.bar}
    >
      <View pointerEvents="none" style={styles.letters}>
        {letters.map((letter) => (
          <Txt
            key={letter}
            variant="strong"
            size={12}
            allowFontScaling={false}
            align="center"
            style={styles.letter}
          >
            {letter}
          </Txt>
        ))}
      </View>
    </View>
  );
};

const styles = StyleSheet.create({
  bar: {
    position: "absolute",
    right: 0,
    top: 6,
    bottom: 6,
    width: 30,
    backgroundColor: colors.surfaceSunk,
  },
  letters: { flex: 1, justifyContent: "space-around" },
  letter: { color: colors.secondary },
});

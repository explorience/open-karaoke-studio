import React, { useRef, useState } from "react";
import {
  Pressable,
  StyleSheet,
  View,
  type TextInputInstance,
} from "react-native";
import { Search } from "lucide-react-native";

import { Field } from "@/components/Field";
import { Txt } from "@/components/Txt";
import { useYoutubeMusicSuggestions } from "@/hooks/api/useYoutubeMusic";
import { useDebouncedValue } from "@/hooks/useDebouncedValue";
import { colors } from "@/lib/theme";

const SUGGEST_DELAY_MS = 150;

interface SearchBoxProps {
  /** The search the results show. */
  query: string;
  /** `picked`: a suggestion someone chose, not what they typed. */
  onSearch: (query: string, how: "typed" | "picked") => void;
}

/**
 * The search box, with YouTube Music's suggestions while typing. Key it by
 * `query`, so a search started somewhere else shows in it.
 */
export const SearchBox: React.FC<SearchBoxProps> = ({ query, onSearch }) => {
  const input = useRef<TextInputInstance>(null);
  const [text, setText] = useState(query);
  const [typing, setTyping] = useState(false);

  const trimmed = text.trim();
  const debounced = useDebouncedValue(trimmed, SUGGEST_DELAY_MS);
  const suggesting = typing && !!trimmed && trimmed !== query;
  const { data: suggestions = [] } = useYoutubeMusicSuggestions(
    debounced,
    suggesting,
  );

  const submit = (value: string, how: "typed" | "picked") => {
    const next = value.trim();
    if (!next) return;
    setText(next);
    setTyping(false);
    input.current?.blur();
    onSearch(next, how);
  };

  return (
    <View>
      <Field
        ref={input}
        icon={Search}
        accessibilityLabel="Song or artist"
        placeholder="Song or artist"
        value={text}
        onChangeText={(value) => {
          setText(value);
          setTyping(true);
        }}
        onClear={() => {
          setText("");
          input.current?.focus();
        }}
        autoCorrect={false}
        returnKeyType="search"
        onSubmitEditing={() => submit(text, "typed")}
      />
      {suggesting && suggestions.length > 0 && (
        <View style={styles.suggestions}>
          {suggestions.map((suggestion) => (
            <Pressable
              key={suggestion}
              accessibilityRole="button"
              onPress={() => submit(suggestion, "picked")}
              style={({ pressed }) => [
                styles.suggestion,
                pressed && styles.pressed,
              ]}
            >
              <Search size={18} color={colors.foregroundFaint} />
              <Txt variant="strong" numberOfLines={1} style={styles.fill}>
                {suggestion}
              </Txt>
            </Pressable>
          ))}
        </View>
      )}
    </View>
  );
};

const styles = StyleSheet.create({
  fill: { flex: 1 },
  suggestions: {
    marginTop: 6,
    borderWidth: 1,
    borderColor: colors.borderFaint,
    backgroundColor: colors.surface,
  },
  suggestion: {
    minHeight: 50,
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
    paddingHorizontal: 14,
    borderBottomWidth: 1,
    borderColor: colors.surfaceRaised,
  },
  pressed: { backgroundColor: colors.surfaceHover },
});

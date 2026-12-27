import React, { useState } from "react";
import { StyleSheet, View } from "react-native";

import { Button } from "@/components/Button";
import { Field } from "@/components/Field";
import { Loading } from "@/components/states";
import { Txt } from "@/components/Txt";
import { useRoster } from "@/hooks/api/useRoster";
import { useSessionStore } from "@/stores/sessionStore";

interface SingerPickerProps {
  /** The phone's own guest, left off the names. */
  borrowedFrom: string;
  busy: boolean;
  onPick: (name: string) => void;
}

/** "Who's singing?" for someone queueing a song on another guest's phone. */
export const SingerPicker: React.FC<SingerPickerProps> = ({
  borrowedFrom,
  busy,
  onPick,
}) => {
  const displayCode = useSessionStore((state) => state.displayCode);
  const roster = useRoster(displayCode ?? undefined);
  const [singer, setSinger] = useState("");
  const [typing, setTyping] = useState(false);

  if (roster.isLoading) return <Loading />;

  const others = (roster.data ?? []).filter(
    ({ name }) => name !== borrowedFrom,
  );
  const showField = typing || others.length === 0;
  const chosen = singer.trim();

  return (
    <View style={styles.stack}>
      {showField ? (
        <>
          <Txt variant="strong">Your name</Txt>
          <Field
            accessibilityLabel="Your name"
            value={singer}
            onChangeText={setSinger}
            placeholder="Your name"
            maxLength={50}
            autoFocus
            autoCapitalize="words"
            autoCorrect={false}
            returnKeyType="done"
            onSubmitEditing={() => chosen && onPick(chosen)}
          />
          {others.length > 0 && (
            <Button
              title="Pick from the names instead"
              variant="quiet"
              compact
              onPress={() => {
                setSinger("");
                setTyping(false);
              }}
            />
          )}
        </>
      ) : (
        <View style={styles.names}>
          {others.map((performer) => (
            <Button
              key={performer.id}
              title={performer.name}
              variant="row"
              selected={singer === performer.name}
              onPress={() => setSinger(performer.name)}
            />
          ))}
          <Button
            title="Someone else…"
            variant="quiet"
            onPress={() => {
              setSinger("");
              setTyping(true);
            }}
          />
        </View>
      )}
      <Button
        title="Add to queue"
        busy={busy}
        disabled={!chosen}
        onPress={() => onPick(chosen)}
      />
    </View>
  );
};

const styles = StyleSheet.create({
  stack: { gap: 14 },
  names: { flexDirection: "row", flexWrap: "wrap", gap: 10 },
});

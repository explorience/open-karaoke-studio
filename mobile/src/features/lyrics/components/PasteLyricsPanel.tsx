import React, { useState } from "react";

import { Button } from "@/components/Button";
import { Field } from "@/components/Field";
import { SheetPanel } from "@/components/Sheet";
import { Txt } from "@/components/Txt";

interface PasteLyricsPanelProps {
  onClose: () => void;
  isSaving: boolean;
  onLyricsConfirmed: (lyrics: string) => void;
}

export const PasteLyricsPanel: React.FC<PasteLyricsPanelProps> = ({
  onClose,
  isSaving,
  onLyricsConfirmed,
}) => {
  const [text, setText] = useState("");
  return (
    <SheetPanel
      onClose={onClose}
      title="Paste lyrics"
      footer={
        <Button
          title="Save lyrics"
          busy={isSaving}
          disabled={!text.trim()}
          onPress={() => onLyricsConfirmed(text.trim())}
        />
      }
    >
      <Txt tone="dim">
        These take the place of the lyrics on the TV. They won&apos;t move in
        time with the song.
      </Txt>
      <Field
        accessibilityLabel="Lyrics"
        placeholder="Paste the words here"
        value={text}
        onChangeText={setText}
        multiline
        style={{ height: 240 }}
      />
    </SheetPanel>
  );
};

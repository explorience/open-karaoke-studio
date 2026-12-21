import React from "react";
import { StyleSheet, View } from "react-native";

import { Loading, Message } from "@/components/states";
import { Txt } from "@/components/Txt";
import { SongRow } from "@/features/songs/components/SongItem";
import { useMyPerformer, useSingerHistory } from "@/hooks/api/useRoster";
import { useSessionStore } from "@/stores/sessionStore";
import type { Song } from "@/types/Song";
import { formatRelativeTime } from "@/utils/formatters";

/** Every song this guest has sung, on any night, so a regular can pick again. */
export const SongsYouveSung: React.FC<{ onOpen: (song: Song) => void }> = ({
  onOpen,
}) => {
  const sessionId = useSessionStore((state) => state.sessionId);
  const me = useMyPerformer();
  const history = useSingerHistory(sessionId ?? undefined, me.performer?.id);

  if (me.isLoading || history.isLoading) return <Loading />;
  if (history.error) {
    return (
      <Message
        text="Your songs didn't load."
        onRetry={() => void history.refetch()}
      />
    );
  }
  const sung = history.data ?? [];
  if (sung.length === 0) {
    return (
      <Message text="Nothing yet. The songs you sing show up here, night after night." />
    );
  }

  return (
    <View style={styles.list}>
      {sung.map(({ song, times_sung, last_sung_at }) => (
        <SongRow
          key={song.id}
          song={song}
          onPress={onOpen}
          detail={
            <View>
              <Txt variant="small" tone="dim" align="right">
                {times_sung === 1 ? "Sung once" : `Sung ${times_sung} times`}
              </Txt>
              <Txt variant="small" tone="faint" align="right">
                {formatRelativeTime(last_sung_at)}
              </Txt>
            </View>
          }
        />
      ))}
    </View>
  );
};

const styles = StyleSheet.create({ list: { paddingHorizontal: 16 } });

import React, { useMemo } from "react";

import {
  AddSongContext,
  type AddSongContextValue,
} from "@/features/songs/components/add-song/addSongContext";
import { useSongCreation } from "@/features/songs/hooks/useSongCreation";

/**
 * Remembers the songs added here, above the add-song screens, so one added on
 * the artist page still shows as added back in the results.
 */
export const AddSongProvider: React.FC<{ children: React.ReactNode }> = ({
  children,
}) => {
  const { addSong, getSubmission } = useSongCreation();
  const value = useMemo<AddSongContextValue>(
    () => ({
      addSong: (song, source) => {
        if (!song.videoId || !song.title) return;
        void addSong({
          videoId: song.videoId,
          title: song.title,
          artists: song.artists.map(({ name, id }) => ({
            name,
            id: id ?? null,
          })),
          album: song.album,
          durationSeconds: song.durationSeconds,
          source,
        });
      },
      getSubmission,
    }),
    [addSong, getSubmission],
  );
  return (
    <AddSongContext.Provider value={value}>{children}</AddSongContext.Provider>
  );
};

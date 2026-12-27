/**
 * StageStandbyScreen - what `/stage` shows while another screen is the stage.
 *
 * It plays nothing and can't start songs. The one thing to do here is move the
 * stage over, which asks first when that would interrupt someone.
 *
 * Like CreateSessionScreen it renders without StageShell, so it must not touch
 * `useStageShell()`.
 */

import React, { useEffect, useState } from "react";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { sessionWebSocketService } from "@/services/sessionWebSocketService";
import { useStageRoleStore } from "@/stores/useStageRoleStore";
import type { PerformanceState } from "@/types/api.gen";
import type { KaraokeQueueItemWithSong } from "@/types/KaraokeQueue";

/** Playing, or paused partway through. */
const isUnderWay = (state: PerformanceState) =>
  state.is_playing ||
  (state.current_time > 0 && state.current_time < state.duration - 1);

/** Whether the stage is in the middle of a song, as the session reports it. */
function useStageMidSong(): boolean {
  const [midSong, setMidSong] = useState(false);
  useEffect(() => {
    const update = ({ state }: { state: PerformanceState }) =>
      setMidSong(isUnderWay(state));
    const cleanups = (
      [
        "performance_state",
        "song_loaded",
        "song_ready",
        "song_failed",
        "playback_play",
        "playback_pause",
      ] as const
    ).map((event) => sessionWebSocketService.on(event, update));
    sessionWebSocketService.requestPerformanceState();
    return () => cleanups.forEach((cleanup) => cleanup());
  }, []);
  return midSong;
}

const StageStandbyScreen: React.FC<{
  current: KaraokeQueueItemWithSong | null;
}> = ({ current }) => {
  const stageConnected = useStageRoleStore((state) => state.stageConnected);
  const moveHere = useStageRoleStore((state) => state.moveHere);
  const midSong = useStageMidSong();
  const [asking, setAsking] = useState(false);

  return (
    <>
      <h1 className="text-center text-4xl font-bold text-foreground">
        {stageConnected
          ? "The stage is already open on another screen"
          : "The other screen has disconnected"}
      </h1>
      <p className="text-center text-xl text-foreground-dim">
        {stageConnected
          ? "Songs play there. This screen stays quiet."
          : "If it doesn't come back in the next half minute, this screen becomes the stage."}
      </p>
      <Button
        variant="accent"
        size="lg"
        className="h-14 px-8 text-xl"
        onClick={() => (midSong && current ? setAsking(true) : moveHere())}
      >
        Move the stage here
      </Button>

      <AlertDialog open={asking} onOpenChange={setAsking}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>
              Move the stage in the middle of a song?
            </AlertDialogTitle>
            <AlertDialogDescription>
              {current?.singer} is singing {current?.song.title}. It will stop
              on the other screen and start again from the beginning on this
              one.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Leave it there</AlertDialogCancel>
            <AlertDialogAction onClick={moveHere}>
              Move the stage
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
};

export default StageStandbyScreen;

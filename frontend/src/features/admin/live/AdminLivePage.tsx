/**
 * Live - running the night from a second device while the stage plays.
 *
 * A remote control for the signed-in host's session: it plays no sound and
 * isn't one of the session's devices (see useLiveSession), so any number can
 * be open. Built for a phone first: one column (two on a wide tablet) with the
 * transport held at the bottom. A laptop shows all three columns at once: the
 * song, its lyrics, and who's next (whose turn, then the queue).
 */

import React, { useState } from "react";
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
import LoadingSpinner from "@/components/ui/LoadingSpinner";
import type { KaraokeQueueItemWithSong } from "@/types/KaraokeQueue";
import LiveLyrics from "./LiveLyrics";
import LiveNowSinging, { LiveTransport } from "./LiveNowSinging";
import LiveTurn from "./LiveTurn";
import LiveUpNext from "./LiveUpNext";
import { RedoAllLyrics } from "./RedoLyrics";
import { findTurnItem } from "@/features/stage/turnItem";
import { canBeSung, useLiveQueue } from "./useLiveQueue";
import { useHostSession, useLiveConnection } from "./useLiveSession";

const LiveSession: React.FC<{
  sessionId: string;
  orderMode: "append" | "rotation";
}> = ({ sessionId, orderMode }) => {
  const { state, connected, controls } = useLiveConnection(sessionId);
  const queue = useLiveQueue(sessionId);
  const { current } = queue;

  // Cutting a singer off takes a second tap: this is a phone in a busy room.
  const [cutOff, setCutOff] = useState<{ title: string; go: () => void }>();
  const orAsk = (title: string, go: () => void) =>
    current && state.is_playing ? setCutOff({ title, go }) : go();

  // The song the TV's handoff screen would start.
  const turnItem = queue.turn ? findTurnItem(queue.turn, queue.upcoming) : null;
  const next = turnItem && canBeSung(turnItem) ? turnItem : null;

  const transport = {
    state,
    controls,
    onSkip: () => orAsk("Skip this song?", queue.skip),
    next,
    onPlayNext: () => next && queue.play(next.id),
    disabled: !connected || !current || queue.isChanging,
    noSong: !current,
    busy: !connected || queue.isChanging,
  };

  return (
    <>
      <div className="grid gap-4 lg:grid-cols-2 xl:min-h-0 xl:flex-1 xl:grid-cols-3 max-xl:lg:[&>*:last-child]:col-span-2">
        <LiveNowSinging
          current={current}
          state={state}
          controls={controls}
          connected={connected}
          transport={
            <LiveTransport {...transport} className="hidden xl:flex" />
          }
        />
        <LiveLyrics
          current={current}
          state={state}
          controls={controls}
          connected={connected}
        />
        {/* The rotation and the queue share a column: both are "who's next". */}
        <div className="flex min-w-0 flex-col gap-4 xl:min-h-0">
          {orderMode === "rotation" && queue.turn && (
            <LiveTurn
              sessionId={sessionId}
              turn={queue.turn}
              upcoming={queue.upcoming}
              className="xl:max-h-[55%]"
            />
          )}
          <LiveUpNext
            sessionId={sessionId}
            queue={queue}
            orderMode={orderMode}
            onPlayNow={(item: KaraokeQueueItemWithSong) =>
              orAsk(`Play ${item.song.title} now?`, () => queue.play(item.id))
            }
          />
        </div>
      </div>
      <div className="sticky -bottom-4 z-20 -mx-4 -mb-4 border-t border-border/40 bg-card p-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] md:-bottom-8 md:-mx-8 md:-mb-8 xl:hidden">
        <LiveTransport {...transport} />
      </div>

      <AlertDialog
        open={cutOff !== undefined}
        onOpenChange={(open) => !open && setCutOff(undefined)}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{cutOff?.title}</AlertDialogTitle>
            <AlertDialogDescription>
              {current?.singer} is still singing {current?.song.title}.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel className="h-12">Keep singing</AlertDialogCancel>
            <AlertDialogAction className="h-12" onClick={() => cutOff?.go()}>
              Cut it off
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
};

const AdminLivePage: React.FC = () => {
  const { data: session, isLoading, error } = useHostSession();

  return (
    <div className="flex flex-col gap-4 xl:h-[calc(100dvh-8.5rem)] xl:min-h-96">
      <RedoAllLyrics />
      {session ? (
        <LiveSession
          key={session.session_id}
          sessionId={session.session_id}
          orderMode={session.queue_order_mode ?? "append"}
        />
      ) : isLoading ? (
        <LoadingSpinner />
      ) : error ? (
        <p>Couldn't look for your session: {error.message}</p>
      ) : (
        <div className="rounded-lg border border-border/40 bg-card p-6 text-card-foreground">
          <p className="text-lg font-semibold">No session is running</p>
          <p className="mt-1 text-muted-foreground">
            Start one on the stage, signed in to this same account. It shows
            here by itself.
          </p>
        </div>
      )}
    </div>
  );
};

export default AdminLivePage;

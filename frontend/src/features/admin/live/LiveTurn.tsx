/**
 * The rotation, run from the Live page: who sings next (the person the TV's
 * handoff screen names once the current song ends) and the circle in order.
 *
 * The same buttons as the TV's handoff screen (skip the turn, add someone at
 * the turn, remove from the rotation with an undo), so a rotation that's gone
 * wrong can be put right from the laptop without walking up to the TV. It
 * renders the server's turn and never works out the turn itself.
 *
 * Each action sends the turn this page was showing. If the TV or a phone moved
 * it first, the server answers 409 and nothing changes; the broadcast that
 * follows shows what did happen.
 */

import React, { useState } from "react";
import { MoreVertical, SkipForward, UserMinus, UserPlus } from "lucide-react";
import { toast } from "sonner";
import { SingerDot } from "@/components/session/SingerDot";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import {
  TurnMovedOnError,
  useInsertPerformer,
  useRemovePerformer,
  useRestorePerformer,
  useSkipTurn,
} from "@/hooks/api/useTurn";
import type {
  KaraokeQueueItemWithSong,
  SessionTurn,
  TurnPerformer,
} from "@/types/KaraokeQueue";
import { LiveSection } from "./LiveSection";

function reportTurnError(error: Error, action: string) {
  if (error instanceof TurnMovedOnError) {
    toast("The turn changed before that landed", {
      description:
        "Someone on the TV or a phone got there first. Nothing changed.",
    });
    return;
  }
  toast.error(`Couldn't ${action}`, { description: error.message });
}

interface LiveTurnProps {
  sessionId: string;
  turn: SessionTurn;
  upcoming: KaraokeQueueItemWithSong[];
  className?: string;
}

const LiveTurn: React.FC<LiveTurnProps> = ({
  sessionId,
  turn,
  upcoming,
  className,
}) => {
  const skipTurn = useSkipTurn(sessionId);
  const insertPerformer = useInsertPerformer(sessionId);
  const removePerformer = useRemovePerformer(sessionId);
  const restorePerformer = useRestorePerformer(sessionId);
  const [adding, setAdding] = useState(false);
  const [newName, setNewName] = useState("");

  const busy =
    skipTurn.isPending ||
    insertPerformer.isPending ||
    removePerformer.isPending ||
    restorePerformer.isPending;
  const upName = turn.performerName ?? "nobody";
  const song = upcoming.find((item) => Number(item.id) === turn.itemId)?.song;

  const skip = () =>
    skipTurn.mutate(
      { expectedPerformerId: turn.performerId },
      { onError: (e) => reportTurnError(e, "skip the turn") },
    );

  const insert = (e: React.FormEvent) => {
    e.preventDefault();
    const name = newName.trim();
    if (!name) return;
    insertPerformer.mutate(
      { expectedPerformerId: turn.performerId, name },
      {
        onSuccess: () => {
          setAdding(false);
          setNewName("");
          toast.success(`${name} is up now`);
        },
        onError: (err) => reportTurnError(err, `add ${name}`),
      },
    );
  };

  // No confirm dialog: the undo toast is the safety net, as on the TV.
  const remove = (performer: TurnPerformer) =>
    removePerformer.mutate(
      { expectedPerformerId: turn.performerId, performerId: performer.id },
      {
        onSuccess: (removed) =>
          toast(`${performer.name} left the rotation`, {
            description: "Their songs are kept, hidden until they're back.",
            duration: 10000,
            action: {
              label: "Undo",
              onClick: () =>
                restorePerformer.mutate(
                  {
                    performerId: removed.id,
                    expectedHolderId: removed.holder_id,
                  },
                  { onError: (e) => reportTurnError(e, "undo that") },
                ),
            },
          }),
        onError: (e) => reportTurnError(e, `remove ${performer.name}`),
      },
    );

  const holder = turn.circle.find((p) => p.id === turn.performerId);

  return (
    <LiveSection title="The rotation" className={className}>
      <div className="space-y-1">
        <p className="text-sm text-muted-foreground">Sings next</p>
        <p className="flex items-center gap-2 text-2xl font-bold">
          {turn.performerId !== null && (
            <SingerDot
              performerId={turn.performerId}
              name={upName}
              className="size-3"
            />
          )}
          {turn.kind === "open" ? "Nobody" : upName}
        </p>
        <p className="text-muted-foreground">
          {turn.kind === "queued" && song
            ? `${song.title} — ${song.artist}`
            : turn.kind === "empty_seat"
              ? "No song queued yet"
              : "Nobody's in the rotation"}
        </p>
      </div>

      <div className="flex flex-wrap gap-2">
        <Button
          variant="outline"
          className="h-11"
          onClick={skip}
          disabled={busy || turn.performerId === null}
        >
          <SkipForward />
          Skip {holder ? `${holder.name}'s` : "this"} turn
        </Button>
        <Button
          variant="outline"
          className="h-11"
          onClick={() => setAdding((open) => !open)}
          disabled={busy}
        >
          <UserPlus />
          Add someone here
        </Button>
        {holder && (
          <Button
            variant="outline"
            className="h-11"
            onClick={() => remove(holder)}
            disabled={busy}
          >
            <UserMinus />
            Remove {holder.name}
          </Button>
        )}
      </div>

      {adding && (
        <form onSubmit={insert} className="flex gap-2">
          <Input
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            placeholder="Their name"
            maxLength={50}
            autoFocus
            className="h-11 text-base"
            aria-label="Name of the person to add"
          />
          <Button
            type="submit"
            className="h-11"
            disabled={busy || !newName.trim()}
          >
            Make them next
          </Button>
        </form>
      )}
      {adding && (
        <p className="text-sm text-muted-foreground">
          They go up now, and {holder?.name ?? "whoever was up"} goes after
          them. Someone removed earlier comes back the same way.
        </p>
      )}

      {turn.circle.length > 0 && (
        <div className="space-y-1">
          <p className="text-sm text-muted-foreground">
            The rotation, in order
          </p>
          <ol>
            {turn.circle.map((performer, index) => (
              <li
                key={performer.id}
                className="flex items-center gap-2 border-b border-border/40 py-1 last:border-b-0"
              >
                <span className="w-5 text-right text-sm text-muted-foreground">
                  {index + 1}
                </span>
                <SingerDot
                  performerId={performer.id}
                  name={performer.name}
                  className="size-2.5"
                />
                <span className="flex-1 truncate">{performer.name}</span>
                <DropdownMenu>
                  <DropdownMenuTrigger asChild>
                    <Button
                      variant="ghost"
                      className="size-11 shrink-0"
                      aria-label={`More for ${performer.name}`}
                      disabled={busy}
                    >
                      <MoreVertical className="size-5" />
                    </Button>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent align="end">
                    <DropdownMenuItem
                      className="min-h-11 text-base"
                      onSelect={() => remove(performer)}
                    >
                      <UserMinus />
                      Remove from the rotation
                    </DropdownMenuItem>
                  </DropdownMenuContent>
                </DropdownMenu>
              </li>
            ))}
          </ol>
        </div>
      )}
    </LiveSection>
  );
};

export default LiveTurn;

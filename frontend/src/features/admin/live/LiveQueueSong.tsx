/**
 * Queue a song for someone - from the Live page, for a guest without a phone,
 * or to put a song back that went in under the wrong name.
 *
 * Pick a name (someone in the rotation, or a new one), search the songbook,
 * tap a song. It's the same add a phone makes, filed under that name: a new
 * name joins the rotation at the end, like any walk-up.
 */

import React, { useState } from "react";
import { ListPlus, Search } from "lucide-react";
import { toast } from "sonner";
import { SingerDot } from "@/components/session/SingerDot";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { useAddToKaraokeQueue } from "@/hooks/api/useKaraokeQueue";
import { useSongs } from "@/hooks/api/useSongs";
import { useDebouncedValue } from "@/hooks/useDebouncedValue";
import type { SessionTurn } from "@/types/KaraokeQueue";
import type { Song } from "@/types/Song";

const MAX_RESULTS = 12;

interface LiveQueueSongProps {
  sessionId: string;
  turn: SessionTurn | null;
}

const LiveQueueSong: React.FC<LiveQueueSongProps> = ({ sessionId, turn }) => {
  const [open, setOpen] = useState(false);
  const [singer, setSinger] = useState("");
  const [someoneElse, setSomeoneElse] = useState(false);
  const [term, setTerm] = useState("");
  const query = useDebouncedValue(term.trim(), 300);
  const addToQueue = useAddToKaraokeQueue(sessionId);

  const people = turn?.circle ?? [];
  const { useSongs: useSongsQuery } = useSongs();
  const results = useSongsQuery(
    {
      q: query,
      limit: MAX_RESULTS,
      offset: 0,
      sort: "relevance",
      direction: "desc",
    },
    { enabled: open && query.length > 0 },
  );
  const songs: Song[] = query ? (results.data ?? []) : [];

  // Start on whoever's up, the person a host is most likely queueing for.
  const reset = () => {
    setSinger(turn?.performerName ?? "");
    setSomeoneElse(people.length === 0);
    setTerm("");
  };

  const add = (song: Song) => {
    const name = singer.trim();
    if (!name) {
      toast.error("Pick who's singing first");
      return;
    }
    addToQueue.mutate(
      { songId: song.id, singer: name },
      {
        onSuccess: () => {
          toast.success(`Queued "${song.title}" for ${name}`);
          setOpen(false);
        },
        onError: (error) =>
          toast.error(`Couldn't queue "${song.title}"`, {
            description: error.message,
          }),
      },
    );
  };

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (next) reset();
        setOpen(next);
      }}
    >
      <DialogTrigger asChild>
        <Button variant="outline" className="h-11 w-full">
          <ListPlus />
          Queue a song for someone
        </Button>
      </DialogTrigger>
      <DialogContent className="max-h-[90dvh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Queue a song for someone</DialogTitle>
          <DialogDescription>
            It goes in their place in the rotation, just as if they'd added it
            from their phone.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-2">
          <p className="text-sm font-medium">Who's singing?</p>
          {!someoneElse ? (
            <div className="flex flex-wrap gap-2">
              {people.map((person) => (
                <Button
                  key={person.id}
                  variant={singer === person.name ? "primary" : "outline"}
                  className="h-10 gap-2 rounded-full"
                  onClick={() => setSinger(person.name)}
                >
                  <SingerDot
                    performerId={person.id}
                    name={person.name}
                    className="size-2.5 ring-2 ring-background/40"
                  />
                  {person.name}
                </Button>
              ))}
              <Button
                variant="ghost"
                className="h-10 rounded-full"
                onClick={() => {
                  setSinger("");
                  setSomeoneElse(true);
                }}
              >
                Someone else…
              </Button>
            </div>
          ) : (
            <div className="flex gap-2">
              <Input
                value={singer}
                onChange={(e) => setSinger(e.target.value)}
                placeholder="Their name"
                maxLength={50}
                autoFocus
                className="h-11 text-base"
                aria-label="Singer's name"
              />
              {people.length > 0 && (
                <Button
                  variant="ghost"
                  className="h-11"
                  onClick={() => {
                    setSinger(turn?.performerName ?? people[0]?.name ?? "");
                    setSomeoneElse(false);
                  }}
                >
                  Pick from the list
                </Button>
              )}
            </div>
          )}
        </div>

        <div className="space-y-2">
          <p className="text-sm font-medium">Which song?</p>
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              value={term}
              onChange={(e) => setTerm(e.target.value)}
              placeholder="Search the songbook"
              className="h-11 pl-9 text-base"
              aria-label="Search the songbook"
            />
          </div>
          {query && results.isLoading && (
            <p className="text-sm text-muted-foreground">Searching…</p>
          )}
          {query && !results.isLoading && songs.length === 0 && (
            <p className="text-sm text-muted-foreground">
              Nothing in the songbook matches "{query}".
            </p>
          )}
          <ul className="divide-y divide-border/40">
            {songs.map((song) => {
              const ready = song.status === "processed";
              return (
                <li key={song.id}>
                  <button
                    type="button"
                    className="flex min-h-12 w-full flex-col items-start rounded px-2 py-2 text-left hover:bg-surface-hover disabled:opacity-50"
                    onClick={() => add(song)}
                    disabled={!ready || addToQueue.isPending}
                  >
                    <span className="font-medium">{song.title}</span>
                    <span className="text-sm text-muted-foreground">
                      {song.artist}
                      {!ready && " · not ready to sing yet"}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      </DialogContent>
    </Dialog>
  );
};

export default LiveQueueSong;

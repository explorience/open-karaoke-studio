import React from "react";
import { ArrowDown, ArrowUp, ChevronsUp, Play, X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { KaraokeQueueItemWithSong } from "@/types/KaraokeQueue";
import LiveQueueSong from "./LiveQueueSong";
import { LiveSection } from "./LiveSection";
import { RedoLyricsButton } from "./RedoLyrics";
import { canBeSung, type LiveQueue } from "./useLiveQueue";

const SongBadges: React.FC<{ item: KaraokeQueueItemWithSong }> = ({ item }) => {
  const failed = item.song.status === "error";
  if (canBeSung(item) && !item.song.lyricsFromTranscript) return null;
  return (
    <span className="flex flex-wrap gap-1.5">
      {failed && <Badge variant="destructive">Failed</Badge>}
      {!failed && !canBeSung(item) && (
        <Badge variant="secondary">Still processing</Badge>
      )}
      {item.song.lyricsFromTranscript && (
        <Badge variant="outline">AI lyrics</Badge>
      )}
    </span>
  );
};

interface LiveUpNextProps {
  sessionId: string;
  queue: LiveQueue;
  /** Free order, or singers taking turns. */
  orderMode: "append" | "rotation";
  onPlayNow: (item: KaraokeQueueItemWithSong) => void;
}

const LiveUpNext: React.FC<LiveUpNextProps> = ({
  sessionId,
  queue,
  orderMode,
  onPlayNow,
}) => {
  const { upcoming } = queue;
  return (
    <LiveSection title="Up next" className="xl:flex-1">
      <LiveQueueSong sessionId={sessionId} turn={queue.turn} />
      {upcoming.length === 0 && (
        <p className="text-muted-foreground">Nothing in the queue.</p>
      )}
      <ol className="divide-y divide-border/40">
        {upcoming.map((item, index) => (
          <li key={item.id} className="space-y-2 py-3 first:pt-0">
            <div className="flex items-center gap-1">
              <div className="min-w-0 flex-1">
                <p className="truncate font-semibold">{item.song.title}</p>
                <p className="truncate text-sm text-muted-foreground">
                  {item.singer} · {item.song.artist}
                </p>
              </div>
              {orderMode === "append" ? (
                <>
                  <Button
                    variant="ghost"
                    className="size-11 shrink-0"
                    disabled={index === 0 || queue.isChanging}
                    onClick={() => queue.move(item.id, -1)}
                    aria-label={`Move ${item.song.title} up`}
                  >
                    <ArrowUp className="size-5" />
                  </Button>
                  <Button
                    variant="ghost"
                    className="size-11 shrink-0"
                    disabled={index === upcoming.length - 1 || queue.isChanging}
                    onClick={() => queue.move(item.id, 1)}
                    aria-label={`Move ${item.song.title} down`}
                  >
                    <ArrowDown className="size-5" />
                  </Button>
                </>
              ) : (
                index > 0 && (
                  <Button
                    variant="ghost"
                    className="h-11 shrink-0 px-2"
                    disabled={queue.isChanging}
                    onClick={() => queue.singNext(item.id)}
                    aria-label={`Make ${item.song.title} next`}
                  >
                    <ChevronsUp className="size-5" />
                    Next
                  </Button>
                )
              )}
              <Button
                variant="outline"
                className="h-11 shrink-0 px-3 text-base"
                disabled={!canBeSung(item) || queue.isChanging}
                onClick={() => onPlayNow(item)}
                aria-label={`Play ${item.song.title} now`}
              >
                <Play className="size-5" />
                Play
              </Button>
              <Button
                variant="ghost"
                className="size-11 shrink-0"
                disabled={queue.isChanging}
                onClick={() => queue.remove(item.id)}
                aria-label={`Remove ${item.song.title}`}
              >
                <X className="size-5" />
              </Button>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <SongBadges item={item} />
              {item.song.lyricsFromTranscript && canBeSung(item) && (
                <RedoLyricsButton song={item.song} />
              )}
            </div>
          </li>
        ))}
      </ol>
    </LiveSection>
  );
};

export default LiveUpNext;

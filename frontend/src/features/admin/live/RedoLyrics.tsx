/** "Redo AI lyrics": one song's button, and the one for every song. */

import React, { useEffect, useRef } from "react";
import { useMutation } from "@tanstack/react-query";
import { Loader2, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { apiSend } from "@/hooks/api/useApi";
import { useProcessingIndicators } from "@/stores/processingIndicatorsStore";
import type { QueueSong } from "@/types/KaraokeQueue";
import {
  useBatchJob,
  useCancelRun,
  usePauseRun,
  useResumeRun,
  useRunJob,
} from "../hooks/useBatchJobs";

interface RedoLyricsButtonProps {
  song: QueueSong;
  /** The song is on stage: its words stay, and the new ones are a copy. */
  onStage?: boolean;
}

export const RedoLyricsButton: React.FC<RedoLyricsButtonProps> = ({
  song,
  onStage = false,
}) => {
  const redo = useMutation<unknown, Error>({
    mutationFn: () => apiSend(`lyrics/songs/${song.id}/redo`, "post"),
    onSuccess: () =>
      toast(`Redoing the lyrics of ${song.title}`, {
        description:
          onStage || song.lyricsHandPicked
            ? "The new ones will be another copy to switch to."
            : "The new ones replace the old ones, unless it starts first.",
      }),
    onError: (error) => toast.error(error.message),
  });

  const job = useProcessingIndicators((s) => s.processingSongs.get(song.id));
  const working = job?.status === "queued" || job?.status === "processing";

  // Say how it went on the device that asked.
  const asked = useRef(false);
  const failed = job?.status === "error";
  const finished = job?.status === "processed";
  const message = job?.message;
  useEffect(() => {
    if (!asked.current || (!failed && !finished)) return;
    asked.current = false;
    if (failed) toast.error(`${song.title}: ${message ?? "that didn't work"}`);
    else toast.success(`${song.title}: ${message ?? "lyrics redone"}`);
  }, [failed, finished, message, song.title]);

  return (
    <Button
      variant="outline"
      className="h-11 gap-2"
      disabled={working || redo.isPending}
      onClick={() => {
        asked.current = true;
        redo.mutate();
      }}
    >
      {working || redo.isPending ? (
        <Loader2 className="animate-spin" />
      ) : (
        <Sparkles />
      )}
      {working ? "Working on lyrics…" : "Redo AI lyrics"}
    </Button>
  );
};

const songs = (n: number) => `${n} ${n === 1 ? "song" : "songs"}`;

export const RedoAllLyrics: React.FC = () => {
  const { data: job } = useBatchJob("redo_ai_lyrics");
  const run = useRunJob();
  const pause = usePauseRun();
  const resume = useResumeRun();
  const stop = useCancelRun();
  if (!job) return null;

  const count = job.modeCounts.missing ?? 0;
  const active = job.activeRun;
  const onError = (error: Error) => toast.error(error.message);

  if (!active) {
    const last = job.lastRun;
    return (
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border/40 bg-card p-3 text-card-foreground">
        <p className="text-sm">
          {count > 0
            ? `${songs(count)} with older AI lyrics`
            : "No songs with older AI lyrics"}
          {last && last.failed > 0 && ` · ${last.failed} failed last time`}
        </p>
        <Button
          variant="outline"
          className="h-11"
          disabled={count === 0 || run.isPending}
          onClick={() =>
            run.mutate({ kind: "redo_ai_lyrics", mode: "missing" }, { onError })
          }
        >
          <Sparkles />
          Redo all{count > 0 && ` (${count})`}
        </Button>
      </div>
    );
  }

  const handled = active.done + active.failed;
  const total = active.total ?? count;
  const paused = active.status === "paused" || active.status === "pausing";
  return (
    <div className="space-y-2 rounded-lg border border-border/40 bg-card p-3 text-card-foreground">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm" role="status">
          {paused ? "Paused: " : "Redoing AI lyrics: "}
          {handled} of {songs(total)}
          {active.failed > 0 && ` · ${active.failed} failed`}
        </p>
        <div className="flex gap-2">
          <Button
            variant="outline"
            className="h-11"
            disabled={pause.isPending || resume.isPending}
            onClick={() =>
              (paused ? resume : pause).mutate(active.id, { onError })
            }
          >
            {paused ? "Resume" : "Pause"}
          </Button>
          <Button
            variant="ghost"
            className="h-11"
            disabled={stop.isPending}
            onClick={() => stop.mutate(active.id, { onError })}
          >
            Stop
          </Button>
        </div>
      </div>
      <Progress value={total ? (handled / total) * 100 : 0} />
    </div>
  );
};

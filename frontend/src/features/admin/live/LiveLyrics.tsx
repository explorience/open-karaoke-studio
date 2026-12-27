import React, { useMemo } from "react";
import { Check, RotateCcw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { getActiveLineIndex } from "@/features/lyrics/components/activeLineTiming";
import { useLyricsOptionActions } from "@/features/lyrics/hooks/useLyricsOptionActions";
import { useLyricsAlignment } from "@/hooks/api/useLyricsAlignment";
import {
  useLyricsOptions,
  type LyricsOption,
} from "@/hooks/api/useLyricsOptions";
import { useSongs } from "@/hooks/api/useSongs";
import { cn } from "@/lib/utils";
import type { PerformanceState } from "@/stores/shared/types";
import type { KaraokeQueueItemWithSong } from "@/types/KaraokeQueue";
import {
  attachWordTimestamps,
  parseLrcData,
  type LrcLine,
} from "@/utils/lrcParser";
import {
  describeLyricsOffset,
  LYRICS_OFFSET_STEP_MS,
} from "@/utils/performanceControls";
import { LiveSection } from "./LiveSection";
import { RedoLyricsButton } from "./RedoLyrics";
import type { LiveControls } from "./useLiveSession";

/** The last line to have started, so a copy always has something to compare. */
function lineAt(lines: LrcLine[], timeMs: number): string {
  const sung = lines.filter((line) => !line.isBlank);
  const started = sung.filter((line) => line.timestamp <= timeMs);
  return (started[started.length - 1] ?? sung[0])?.content ?? "";
}

const LyricsCopy: React.FC<{
  option: LyricsOption;
  timeMs: number;
  disabled: boolean;
  onPick: () => void;
}> = ({ option, timeMs, disabled, onPick }) => {
  const lrc = option.shiftedLrc ?? option.lrc;
  const lines = useMemo(() => parseLrcData(lrc ?? "")?.lines ?? [], [lrc]);
  return (
    <button
      type="button"
      onClick={onPick}
      disabled={disabled || option.isCurrent}
      aria-pressed={option.isCurrent}
      className={cn(
        "flex min-h-14 w-full items-center gap-3 rounded-md border px-3 py-2 text-left transition-colors",
        option.isCurrent
          ? "border-primary bg-primary/10"
          : "border-border/40 hover:bg-surface-hover disabled:opacity-50",
      )}
    >
      <span className="min-w-0 flex-1">
        <span className="block text-sm font-semibold">
          {option.label}
          {!option.timed && " (no timing yet)"}
        </span>
        <span className="block truncate text-sm text-muted-foreground">
          {lines.length > 0
            ? lineAt(lines, timeMs)
            : option.plain?.trim().split("\n")[0]}
        </span>
      </span>
      {option.isCurrent && <Check className="size-5 shrink-0 text-primary" />}
    </button>
  );
};

interface LiveLyricsProps {
  current: KaraokeQueueItemWithSong | null;
  state: PerformanceState;
  controls: LiveControls;
  connected: boolean;
}

const LiveLyrics: React.FC<LiveLyricsProps> = ({
  current,
  state,
  controls,
  connected,
}) => {
  const songId = current?.songId ?? null;
  const { useSong } = useSongs();
  const { data: song } = useSong(songId ?? "");
  const { words } = useLyricsAlignment(songId ?? undefined);
  const { data: options = [] } = useLyricsOptions(songId);
  const { pick, isSwitching } = useLyricsOptionActions(songId);

  const lines = useMemo(() => {
    const parsed = parseLrcData(song?.syncedLyrics ?? "")?.lines ?? [];
    return words?.length ? attachWordTimestamps(parsed, words) : parsed;
  }, [song?.syncedLyrics, words]);

  // As the stage works it out: the offset is added to the playback time.
  const offset = state.lyrics_offset;
  const timeMs = state.current_time * 1000 + offset;
  const active = getActiveLineIndex(lines, timeMs);
  const next = lines.find(
    (line, index) =>
      !line.isBlank && (active >= 0 ? index > active : line.timestamp > timeMs),
  );

  if (!current) {
    return (
      <LiveSection title="Lyrics for this song">
        <p className="text-muted-foreground">
          They show here once someone sings.
        </p>
      </LiveSection>
    );
  }

  return (
    <LiveSection title="Lyrics for this song">
      <div className="min-h-24 rounded-md bg-surface p-3 text-surface-foreground">
        {lines.length > 0 ? (
          <>
            <p className="text-xl font-bold" data-testid="live-line">
              {lines[active]?.content || "♪"}
            </p>
            <p className="mt-1 text-base opacity-60">{next?.content}</p>
          </>
        ) : (
          <p className="opacity-70">
            {song?.plainLyrics
              ? "These lyrics have no timing, so the stage shows them all at once."
              : "This song has no lyrics."}
          </p>
        )}
      </div>

      <div className="space-y-2">
        <div className="flex gap-2">
          <Button
            variant="outline"
            className="h-12 flex-1 text-base"
            disabled={!connected}
            onClick={() =>
              controls.setLyricsOffset(offset - LYRICS_OFFSET_STEP_MS)
            }
          >
            Later
          </Button>
          <Button
            variant="outline"
            className="h-12 flex-1 text-base"
            disabled={!connected}
            onClick={() =>
              controls.setLyricsOffset(offset + LYRICS_OFFSET_STEP_MS)
            }
          >
            Earlier
          </Button>
          <Button
            variant="ghost"
            className="size-12 shrink-0"
            disabled={!connected || offset === 0}
            onClick={() => controls.setLyricsOffset(0)}
            aria-label="Put the lyrics timing back"
          >
            <RotateCcw className="size-5" />
          </Button>
        </div>
        <p className="text-sm text-muted-foreground" role="status">
          {describeLyricsOffset(offset)}
        </p>
      </div>

      {options.length > 0 && (
        <div className="space-y-2">
          <h3 className="text-sm font-semibold">Copies of the lyrics</h3>
          {options.map((option) => (
            <LyricsCopy
              key={option.id}
              option={option}
              timeMs={timeMs}
              disabled={isSwitching}
              onPick={() => pick(option, "dropdown")}
            />
          ))}
        </div>
      )}
      {current.song.lyricsFromTranscript && (
        <RedoLyricsButton key={current.songId} song={current.song} onStage />
      )}
    </LiveSection>
  );
};

export default LiveLyrics;

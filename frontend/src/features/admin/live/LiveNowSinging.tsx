import React from "react";
import { Pause, Play, RotateCcw, SkipForward } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Slider } from "@/components/ui/slider";
import { useSongs } from "@/hooks/api/useSongs";
import { cn } from "@/lib/utils";
import type { PerformanceState } from "@/stores/shared/types";
import type { KaraokeQueueItemWithSong } from "@/types/KaraokeQueue";
import { formatTime } from "@/utils/formatters";
import type { LiveControls, LiveLevel } from "./useLiveSession";
import { LiveSection } from "./LiveSection";

interface TransportProps {
  state: PerformanceState;
  controls: LiveControls;
  onSkip: () => void;
  /** Whose turn is next and can start, for Play once the song has ended. */
  next: KaraokeQueueItemWithSong | null;
  onPlayNext: () => void;
  disabled: boolean;
  /** No song is on the stage. */
  noSong: boolean;
  /** Changing the queue or offline: Play next waits for that, not for a song. */
  busy: boolean;
  className?: string;
}

/** Restart, play/pause, skip. On a phone or tablet it stays at the bottom of the screen. */
export const LiveTransport: React.FC<TransportProps> = ({
  state,
  controls,
  onSkip,
  next,
  onPlayNext,
  disabled,
  noSong,
  busy,
  className,
}) => {
  const ended =
    !state.is_playing &&
    state.duration > 0 &&
    state.current_time >= state.duration - 0.5;
  // Once a song ends the TV shows whose turn it is, so Play starts that turn.
  // Restart is still there to sing the last song again.
  const playsNext = (ended || noSong) && next !== null;
  const playPause = () => {
    if (playsNext) onPlayNext();
    else if (state.is_playing) controls.pause();
    else if (ended) controls.restart();
    else controls.play();
  };
  return (
    <div className={cn("flex gap-2", className)}>
      <Button
        variant="outline"
        className="h-14 w-14 shrink-0"
        onClick={controls.restart}
        disabled={disabled || !state.is_ready}
        aria-label="Start the song over"
      >
        <RotateCcw className="size-5" />
      </Button>
      <Button
        size="xl"
        className="min-w-0 flex-1"
        onClick={playPause}
        disabled={playsNext ? busy : disabled || !state.is_ready}
      >
        {state.is_playing && !playsNext ? (
          <Pause className="size-6" />
        ) : (
          <Play className="size-6" />
        )}
        {playsNext ? (
          <span className="truncate">Play next: {next.singer}</span>
        ) : state.is_playing ? (
          "Pause"
        ) : (
          "Play"
        )}
      </Button>
      <Button
        variant="outline"
        className="h-14 shrink-0 px-4 text-base font-semibold"
        onClick={onSkip}
        disabled={disabled}
      >
        <SkipForward className="size-5" />
        Skip
      </Button>
    </div>
  );
};

interface LiveNowSingingProps {
  current: KaraokeQueueItemWithSong | null;
  state: PerformanceState;
  controls: LiveControls;
  connected: boolean;
  transport: React.ReactNode;
}

const LiveNowSinging: React.FC<LiveNowSingingProps> = ({
  current,
  state,
  controls,
  connected,
  transport,
}) => {
  const { useSong } = useSongs();
  const { data: song } = useSong(current?.songId ?? "");
  const levels: { control: LiveLevel; label: string }[] = [
    { control: "vocal_volume", label: "Vocals" },
    ...(song?.backingVocalPath
      ? [{ control: "backing_vocal_volume" as const, label: "Backing vocals" }]
      : []),
    { control: "instrumental_volume", label: "Music" },
  ];

  return (
    <LiveSection title="Now singing">
      {!current ? (
        <p className="text-muted-foreground">Nobody is singing right now.</p>
      ) : (
        <>
          <div className="min-w-0">
            <p className="truncate text-2xl font-bold">{current.singer}</p>
            <p className="text-base">
              {current.song.title}
              <span className="text-muted-foreground">
                {" "}
                · {current.song.artist}
              </span>
            </p>
          </div>
          <div className="space-y-1">
            <div
              className="h-2 overflow-hidden rounded-full bg-primary/20"
              aria-hidden
            >
              <div
                className="h-full bg-primary"
                style={{
                  width: `${state.duration ? Math.min(100, (state.current_time / state.duration) * 100) : 0}%`,
                }}
              />
            </div>
            <div className="flex justify-between text-sm tabular-nums text-muted-foreground">
              <span>{formatTime(state.current_time)}</span>
              <span>
                {state.is_ready ? formatTime(state.duration) : "Loading…"}
              </span>
            </div>
          </div>
          {transport}
          <div className="space-y-1">
            {levels.map(({ control, label }) => (
              <div key={control} className="grid grid-cols-[1fr_auto] text-sm">
                <span>{label}</span>
                <Slider
                  value={[state[control]]}
                  min={0}
                  max={1}
                  step={0.05}
                  disabled={!connected}
                  onValueChange={([value]) => controls.setLevel(control, value)}
                  className="order-last col-span-2 h-11"
                  thumbClassName="size-6"
                  aria-label={`${label} level`}
                />
                <span className="tabular-nums">
                  {Math.round(state[control] * 100)}%
                </span>
              </div>
            ))}
          </div>
        </>
      )}
    </LiveSection>
  );
};

export default LiveNowSinging;

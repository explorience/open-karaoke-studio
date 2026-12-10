/**
 * LyricsOptionsPanel - every copy of the song's lyrics side by side, while the
 * song keeps playing, so whoever has the mouse can pick the one that follows
 * the singing.
 *
 * Each timed column lights its own line against the same playback time; plain
 * lyrics show as they are (they may have the right words when nothing else
 * does) and get timed once picked. Two modes, from the two buttons:
 *
 * - Wrong words: options whose words differ from what's on screen.
 * - Out of sync: the lyrics on screen next to other timings of them (with or
 *   without the whole-song shift, other sources' copies with nearly the same
 *   words), plus big earlier/later nudges for when all are equally late.
 *
 * The button at the bottom right asks the app for a fix, however many columns
 * there are: other lyrics, or these timed from the recording.
 *
 * The TV is only 540 px high, so the lyrics shrink to keep the buttons on it.
 *
 * Opened from the stage rail, or from a phone in the session
 * (useLyricsSessionSync). Picks save for the song.
 */

import React, { useMemo } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { useLyricsFixes } from "@/features/performance/hooks/useLyricsFixes";
import { useSongPosition } from "@/features/player/hooks/useSongPosition";
import { useLyricsOptions } from "@/hooks/api/useLyricsOptions";
import { cn } from "@/lib/utils";
import type { LyricsOptionsMode } from "@/services/sessionWebSocketService";
import { useKaraokePlayerStore } from "@/stores/useKaraokePlayerStore";
import { useLyricsOptionsPanelStore } from "@/stores/useLyricsOptionsPanelStore";
import { parseLrcData } from "@/utils/lrcParser";
import { useLyricsOptionActions } from "../hooks/useLyricsOptionActions";
import { getActiveLineIndex } from "./activeLineTiming";
import {
  timingColumns,
  wordsColumns,
  type LyricsColumn,
} from "./lyricsOptionColumns";

const NUDGE_MS = 1000;
const LINES_BEFORE = 1;
const LINES_AFTER = 3;

const OptionLines: React.FC<{ lrc: string }> = ({ lrc }) => {
  const position = useSongPosition(0.25);
  const lyricsOffset = useKaraokePlayerStore((s) => s.lyricsOffset);
  const lines = useMemo(() => parseLrcData(lrc)?.lines ?? [], [lrc]);
  const content = useMemo(() => lines.filter((l) => !l.isBlank), [lines]);
  const active = getActiveLineIndex(content, position * 1000 + lyricsOffset);
  const from = Math.max(0, active - LINES_BEFORE);
  const shown = content.slice(from, from + LINES_BEFORE + LINES_AFTER + 1);

  return (
    <ol className="flex flex-col gap-1.5">
      {shown.map((line, i) => {
        const isActive = from + i === active;
        return (
          <li
            key={`${line.timestamp}-${from + i}`}
            className={cn(
              "leading-snug transition-colors",
              isActive
                ? "text-lg font-semibold text-foreground"
                : "text-base text-foreground-dim",
            )}
          >
            {line.content}
          </li>
        );
      })}
      {active < 0 && (
        <li className="text-sm text-foreground-dim">Starts soon…</li>
      )}
    </ol>
  );
};

const OptionColumn: React.FC<{
  column: LyricsColumn;
  disabled: boolean;
  onUse: (column: LyricsColumn, restart: boolean) => void;
}> = ({ column, disabled, onUse }) => (
  <div
    className={cn(
      "flex min-h-0 w-[17rem] shrink-0 flex-col gap-3 rounded-lg border p-4",
      column.onScreen
        ? "border-primary/60 bg-primary/5"
        : "border-glass-border/30 bg-glass/10",
    )}
  >
    {/* Set apart from the lyrics, or the note reads as their first line. */}
    <div className="flex flex-col items-start gap-1.5 border-b border-glass-border/30 pb-3">
      <span className="text-base font-semibold">{column.title}</span>
      {column.note && (
        <Badge variant={column.onScreen ? "default" : "secondary"}>
          {column.note}
        </Badge>
      )}
    </div>
    <div className="min-h-0 shrink grow basis-[11rem] overflow-hidden">
      {column.lrc ? (
        <OptionLines lrc={column.lrc} />
      ) : (
        <p className="whitespace-pre-line text-base text-foreground-dim">
          {column.plain}
        </p>
      )}
    </div>
    {!column.onScreen && (
      <div className="flex gap-2">
        <Button
          disabled={disabled}
          onClick={() => onUse(column, false)}
          className="h-11 flex-1 px-3 text-base font-semibold"
        >
          Use this
        </Button>
        <Button
          variant="outline"
          disabled={disabled}
          onClick={() => onUse(column, true)}
          className="h-11 px-3 text-sm"
        >
          Use and restart
        </Button>
      </div>
    )}
  </div>
);

const TITLES: Record<LyricsOptionsMode, { title: string; hint: string }> = {
  words: {
    title: "Wrong words?",
    hint: "Every version of the lyrics we found. Pick the one that matches what's sung.",
  },
  timing: {
    title: "Out of sync?",
    hint: "The same lyrics timed different ways. Pick the one that follows the singing.",
  },
};

interface LyricsOptionsPanelProps {
  songId: string | null;
}

const LyricsOptionsPanel: React.FC<LyricsOptionsPanelProps> = ({ songId }) => {
  const open = useLyricsOptionsPanelStore((s) => s.open);
  const mode = useLyricsOptionsPanelStore((s) => s.mode);
  const openPanel = useLyricsOptionsPanelStore((s) => s.openPanel);
  const closePanel = useLyricsOptionsPanelStore((s) => s.closePanel);
  const { data: options = [], isLoading } = useLyricsOptions(songId, open);
  const { pick, isSwitching } = useLyricsOptionActions(songId);
  const fixes = useLyricsFixes();
  const lyricsOffset = useKaraokePlayerStore((s) => s.lyricsOffset);
  const setLyricsOffset = useKaraokePlayerStore((s) => s.setLyricsOffset);

  const columns = useMemo(
    () => (mode === "words" ? wordsColumns(options) : timingColumns(options)),
    [mode, options],
  );
  const choices = columns.filter((c) => !c.onScreen);

  const use = (column: LyricsColumn, restart: boolean) =>
    pick(column.option, column.via, {
      timing: column.timing,
      restart,
      onDone: closePanel,
    });

  const askForFix = () => {
    // Every version here is wrong, so the search mustn't put one of them up.
    fixes.report(
      mode,
      mode === "words" ? choices.map((c) => c.option.id) : undefined,
    );
    closePanel();
  };

  let fixLabel = "Time these from the recording";
  if (fixes.reported.has(mode)) fixLabel = "Asked for a fix";
  else if (mode === "words")
    fixLabel =
      choices.length > 0
        ? "None of these: look for other lyrics"
        : "Look for other lyrics";

  return (
    <Dialog open={open} onOpenChange={(next) => !next && closePanel()}>
      <DialogContent className="flex max-h-[96vh] w-[94vw] max-w-[94vw] flex-col gap-4 p-4 sm:max-w-[94vw] lg:p-6">
        <DialogHeader>
          <div className="flex flex-wrap items-center gap-4 pr-8">
            <DialogTitle className="text-2xl">{TITLES[mode].title}</DialogTitle>
            <ToggleGroup
              type="single"
              value={mode}
              onValueChange={(value) =>
                value && openPanel(value as LyricsOptionsMode)
              }
              className="ml-auto"
            >
              <ToggleGroupItem value="words" className="h-10 px-4 text-base">
                Wrong words
              </ToggleGroupItem>
              <ToggleGroupItem value="timing" className="h-10 px-4 text-base">
                Out of sync
              </ToggleGroupItem>
            </ToggleGroup>
          </div>
          <DialogDescription className="text-base">
            {TITLES[mode].hint} The song keeps playing.
          </DialogDescription>
        </DialogHeader>

        <div className="flex min-h-0 gap-3 overflow-x-auto pb-2">
          {columns.map((column) => (
            <OptionColumn
              key={column.key}
              column={column}
              disabled={isSwitching}
              onUse={use}
            />
          ))}
          {!isLoading && choices.length === 0 && (
            <div className="flex flex-1 flex-col items-start justify-center gap-3 rounded-lg border border-dashed border-glass-border/30 p-6">
              <p className="text-lg">
                {mode === "words"
                  ? "No other lyrics found for this song."
                  : "No other timing for these lyrics yet."}
              </p>
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-3 border-t border-glass-border/20 pt-4">
          {mode === "timing" && (
            <>
              <span className="hidden text-base text-foreground-dim lg:inline">
                All of them late or early?
              </span>
              <Button
                variant="outline"
                className="h-11 text-base"
                onClick={() => setLyricsOffset(lyricsOffset + NUDGE_MS)}
              >
                Lyrics 1 s earlier
              </Button>
              <Button
                variant="outline"
                className="h-11 text-base"
                onClick={() => setLyricsOffset(lyricsOffset - NUDGE_MS)}
              >
                Lyrics 1 s later
              </Button>
              {fixes.canSaveOffset && (
                <Button
                  className="h-11 text-base"
                  disabled={fixes.isSaving}
                  onClick={fixes.saveOffset}
                >
                  Keep this timing
                </Button>
              )}
            </>
          )}
          <Button
            variant="outline"
            className="ml-auto h-11 text-base"
            onClick={askForFix}
            disabled={
              isLoading ||
              !fixes.hasLyrics ||
              fixes.isReporting ||
              fixes.reported.has(mode)
            }
          >
            {fixLabel}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
};

export default LyricsOptionsPanel;

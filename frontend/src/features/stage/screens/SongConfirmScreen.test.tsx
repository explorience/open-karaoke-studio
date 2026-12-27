import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen } from "@testing-library/react";
import { render } from "@/test/utils";
import { usePlaybackStateStore } from "@/stores/usePlaybackStateStore";
import type {
  KaraokeQueueItemWithSong,
  SessionTurn,
} from "@/types/KaraokeQueue";
import type { SessionPerformer } from "@/types/SessionPerformer";
import type { Song } from "@/types/Song";
import { StageQueueContext } from "../StageShellContext";
import SongConfirmScreen from "./SongConfirmScreen";

const actions = vi.hoisted(() => ({
  handlePlayAs: vi.fn(),
  handleAddToQueue: vi.fn(),
}));
vi.mock("@/features/songs/hooks/useSongActions", () => ({
  useSongActions: () => actions,
}));
vi.mock("../components/StageNowPlaying", () => ({ default: () => null }));

const song = {
  id: "new",
  title: "New Song",
  artist: "Someone",
  status: "processed",
} as Song;
const turn: SessionTurn = {
  kind: "open",
  performerId: null,
  performerName: null,
  itemId: null,
  circle: [],
};
const roster = [{ id: 1, name: "Marina" }] as SessionPerformer[];
const playing = {
  id: 5,
  songId: "old",
  singer: "Jess",
  song: { id: "old", title: "Pop The Trunk" },
} as KaraokeQueueItemWithSong;

const ui = (current: KaraokeQueueItemWithSong | null) => (
  <StageQueueContext.Provider value={{ current, upcoming: [], turn }}>
    <SongConfirmScreen song={song} roster={roster} turn={turn} />
  </StageQueueContext.Provider>
);
const press = (key: string) =>
  fireEvent.keyDown(document.body, { key, code: key });

describe("SongConfirmScreen", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    usePlaybackStateStore.getState().clearSong();
  });

  it("starts on Sing it now when nobody is singing", () => {
    render(ui(null));
    fireEvent.click(screen.getByText("Marina"));
    expect(screen.queryByRole("status")).toBeNull();
    press("Enter");
    expect(actions.handlePlayAs).toHaveBeenCalledWith("Marina");
  });

  it("says whose song would stop, and Enter only queues", () => {
    render(ui(playing));
    fireEvent.click(screen.getByText("Marina"));
    expect(screen.getByRole("status")).toHaveTextContent(
      "Jess is singing Pop The Trunk",
    );
    press("Enter");
    expect(actions.handlePlayAs).not.toHaveBeenCalled();
    expect(actions.handleAddToQueue).toHaveBeenCalledWith("Marina");
  });

  it("still lets someone choose to stop the song", () => {
    render(ui(playing));
    fireEvent.click(screen.getByText("Marina"));
    press("ArrowLeft");
    press("Enter");
    expect(actions.handlePlayAs).toHaveBeenCalledWith("Marina");
  });

  it("goes back to queueing when another song starts meanwhile", () => {
    const { rerender } = render(ui(null));
    fireEvent.click(screen.getByText("Marina"));
    press("ArrowLeft");
    rerender(ui(playing));
    press("Enter");
    expect(actions.handlePlayAs).not.toHaveBeenCalled();
    expect(actions.handleAddToQueue).toHaveBeenCalledWith("Marina");
  });

  it("doesn't warn about a song that is over", () => {
    usePlaybackStateStore.setState({ songEnded: true });
    render(ui(playing));
    expect(screen.queryByRole("status")).toBeNull();
  });
});

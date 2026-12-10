import { describe, expect, it } from "vitest";
import type { KaraokeQueueItemWithSong } from "@/types/KaraokeQueue";
import { movedOrder } from "./useLiveQueue";

const queue = ["a", "b", "c"].map((id) => ({ id }) as KaraokeQueueItemWithSong);
const ids = (order: { id: string }[]) => order.map((item) => item.id).join("");

describe("movedOrder", () => {
  it("moves a song one place, numbering from 1", () => {
    expect(ids(movedOrder(queue, "c", -1))).toBe("acb");
    expect(ids(movedOrder(queue, "a", 1))).toBe("bac");
    expect(movedOrder(queue, "a", 1)[0]).toEqual({ id: "b", position: 1 });
  });

  it("leaves the ends where they are", () => {
    expect(ids(movedOrder(queue, "a", -1))).toBe("abc");
    expect(ids(movedOrder(queue, "c", 1))).toBe("abc");
  });
});

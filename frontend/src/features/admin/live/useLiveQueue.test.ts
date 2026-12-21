import { describe, expect, it } from "vitest";
import { makeQueueItem } from "@/test/factories";
import { movedOrder } from "./useLiveQueue";

const queue = [1, 2, 3].map((id) => makeQueueItem({ id }));
const ids = (order: { id: number }[]) => order.map((item) => item.id).join("");

describe("movedOrder", () => {
  it("moves a song one place, numbering from 1", () => {
    expect(ids(movedOrder(queue, 3, -1))).toBe("132");
    expect(ids(movedOrder(queue, 1, 1))).toBe("213");
    expect(movedOrder(queue, 1, 1)[0]).toEqual({ id: 2, position: 1 });
  });

  it("leaves the ends where they are", () => {
    expect(ids(movedOrder(queue, 1, -1))).toBe("123");
    expect(ids(movedOrder(queue, 3, 1))).toBe("123");
  });
});

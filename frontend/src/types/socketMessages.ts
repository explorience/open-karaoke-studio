/**
 * The member of a socket message union a `type` belongs to. Unlike `Extract`,
 * it also finds a message that covers several types (`PlayerStateMessage`).
 */
export type MessageOfType<
  Message extends { type: string },
  Type extends Message["type"],
> = Message extends unknown
  ? Type extends Message["type"]
    ? Message
    : never
  : never;

/**
 * Shared types for karaoke player stores
 */

import type {
  PerformanceState,
  UpdatePerformanceControlMessage,
} from "@/types/api.gen";

export type { PerformanceState };

/** What any device in the session may change. */
export type PerformanceControlName = UpdatePerformanceControlMessage["control"];

/** What a performance control can be set to, over the session socket. */
export type ControlValue = UpdatePerformanceControlMessage["value"];

// Mini-player position interface
export interface MiniPlayerPosition {
  x: number;
  y: number;
}

// Local update tracking for debouncing WebSocket echoes
export interface LocalUpdateTracker {
  [key: string]: { value: unknown; timestamp: number };
}

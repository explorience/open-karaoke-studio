import { useApiQuery } from "./useApi";
import { createLogger } from "@/lib/logger";
import type {
  AllPerformancesResponse,
  PerformanceHistoryItem,
  PerformanceHistoryResponse,
} from "@/types/api.gen";

export type {
  PerformanceHistoryItem,
  PerformanceHistoryResponse,
  AllPerformancesResponse,
};

const logger = createLogger("hook:performanceHistory");

const QUERY_KEYS = {
  performanceHistory: (limit: number, offset: number) =>
    ["performance-history", limit, offset] as const,
};

export function usePerformanceHistory(limit = 50, offset = 0) {
  logger.debug("Fetching performance history", { limit, offset });
  return useApiQuery<
    PerformanceHistoryResponse,
    readonly [string, number, number]
  >(
    QUERY_KEYS.performanceHistory(limit, offset),
    `performance-history?limit=${limit}&offset=${offset}`,
  );
}

/** Every finished performance the host may read, newest first. */
export function useAllPerformances() {
  return useApiQuery<AllPerformancesResponse, readonly [string, string]>(
    ["performance-history", "all"] as const,
    "performance-history/all",
  );
}

import { useApiQuery } from "@/hooks/api/useApi";
import type { DemoStatusResponse } from "@/types/api.gen";

/** Whether this server offers the live demo ("Try it live"). */
export function useDemoStatus() {
  const query = useApiQuery<DemoStatusResponse>(["demo", "status"], "demo", {
    staleTime: 5 * 60 * 1000,
    retry: false,
  });
  return { enabled: query.data?.enabled ?? false };
}

import { serverUrlFor } from "@/stores/serverStore";

/** The address of one of the server's WebSockets, e.g. `socketUrl("/ws/jobs")`. */
export function socketUrl(path: string): string {
  return serverUrlFor(path).replace(/^http/, "ws");
}

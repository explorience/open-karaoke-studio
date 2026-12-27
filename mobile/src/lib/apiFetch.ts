import { apiFetch as webApiFetch } from "@web/lib/apiFetch";

import { serverUrlFor, useServerStore } from "@/stores/serverStore";

export { RETRY_WINDOW_MS } from "@web/lib/apiFetch";

/**
 * `fetch` rejects with a TypeError when a request never got an answer, and the
 * web app's `apiFetch` retries reads on exactly that. Expo's `fetch` rejects
 * with its own error class instead, so turn it back into the standard one.
 */
const nativeFetch = globalThis.fetch;
globalThis.fetch = async (input, init) => {
  try {
    return await nativeFetch(input, init);
  } catch (error) {
    if (init?.signal?.aborted || error instanceof TypeError) throw error;
    throw new TypeError(error instanceof Error ? error.message : String(error));
  }
};

/** The web app's `apiFetch` (retries and all), sent to the chosen server. */
export function apiFetch(
  input: RequestInfo | URL,
  init?: RequestInit,
): Promise<Response> {
  if (typeof input === "string" && input.startsWith("/")) {
    if (!useServerStore.getState().serverUrl) {
      return Promise.reject(new Error("No karaoke server chosen yet"));
    }
    return webApiFetch(serverUrlFor(input), init);
  }
  return webApiFetch(input, init);
}

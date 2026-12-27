/**
 * The address of one of the server's WebSockets, e.g. `socketUrl("/ws/jobs")`.
 *
 * On its own so the phone app (`mobile/`), which has no page address to work
 * from, can supply its own and share the socket services as they are.
 */
export function socketUrl(path: string): string {
  if (import.meta.env.DEV) {
    // Development: the page's own host, so Vite's proxy passes it on.
    return `${window.location.protocol === "https:" ? "wss:" : "ws:"}//${window.location.host}${path}`;
  }
  // Production: straight to the API, or through nginx on the page's host.
  const backendUrl =
    import.meta.env.VITE_BACKEND_URL ||
    `${window.location.protocol}//${window.location.host}`;
  return `${backendUrl.replace("http", "ws")}${path}`;
}

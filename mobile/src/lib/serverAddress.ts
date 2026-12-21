/**
 * Working out which server to talk to. A web page knows its own; this app
 * learns it from the TV's QR code, which is the join page's full address
 * (`https://karaoke.example/join/WXYZ`), or from the guest typing it.
 */

export const SESSION_CODE_LENGTH = 4;

const CODE = /^[A-Z]{4}$/;

const LOOPBACK = /^(localhost|127(\.\d+){3}|\[::1\]|0\.0\.0\.0)$/i;

export type ScanResult =
  | { kind: "join"; serverUrl: string; code: string }
  /** A karaoke code, but the TV's browser was opened on `localhost`. */
  | { kind: "unreachable" }
  | { kind: "other" };

/** `WXYZ` from whatever was typed or pasted: letters only, uppercase. */
export function cleanSessionCode(text: string): string {
  return text
    .replace(/[^a-zA-Z]/g, "")
    .toUpperCase()
    .slice(0, SESSION_CODE_LENGTH);
}

function parseUrl(text: string): URL | null {
  try {
    const url = new URL(text);
    return /^https?:$/.test(url.protocol) && url.hostname ? url : null;
  } catch {
    return null;
  }
}

/** Read a scanned QR code. */
export function parseScannedCode(data: string): ScanResult {
  const url = parseUrl(data.trim());
  const code = url?.pathname.match(/^\/join\/([^/]+)\/?$/)?.[1]?.toUpperCase();
  if (!url || !code || !CODE.test(code)) return { kind: "other" };
  if (LOOPBACK.test(url.hostname)) return { kind: "unreachable" };
  return { kind: "join", serverUrl: `${url.protocol}//${url.host}`, code };
}

/** An address on someone's home network rather than on the internet. */
function isLocalHost(host: string): boolean {
  return (
    /^\d+(\.\d+){3}$/.test(host) ||
    !host.includes(".") ||
    /\.local$/i.test(host)
  );
}

/**
 * A typed server address as `scheme://host[:port]`, or null if it isn't one.
 * Without a scheme, home-network addresses get http and the rest https.
 */
export function normalizeServerUrl(text: string): string | null {
  const typed = text.trim();
  if (!typed || /\s/.test(typed)) return null;

  if (/^[a-z][a-z\d+.-]*:\/\//i.test(typed)) {
    const url = parseUrl(typed);
    return url ? `${url.protocol}//${url.host}` : null;
  }

  const host = typed.split("/")[0].replace(/:\d+$/, "");
  const url = parseUrl(`${isLocalHost(host) ? "http" : "https"}://${typed}`);
  return url ? `${url.protocol}//${url.host}` : null;
}

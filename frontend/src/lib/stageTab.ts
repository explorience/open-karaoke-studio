/**
 * This tab's id as a stage, so the server can tell a reloaded stage from a
 * second one. A device id can't: two tabs of one browser are the same device.
 *
 * It lives in sessionStorage only while the page is going away. Duplicating a
 * tab copies its sessionStorage, so an id left there would make the copy pass
 * for the original and both would play.
 */

const STAGE_TAB_KEY = "karaoke-stage-tab";

function newId(): string {
  // Not crypto.randomUUID: it's missing on a plain http:// LAN address.
  const bytes = crypto.getRandomValues(new Uint8Array(12));
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

function takeStoredId(): string | null {
  try {
    const stored = sessionStorage.getItem(STAGE_TAB_KEY);
    sessionStorage.removeItem(STAGE_TAB_KEY);
    return stored;
  } catch {
    return null;
  }
}

export const stageTabId = takeStoredId() ?? newId();

window.addEventListener("pagehide", () => {
  try {
    sessionStorage.setItem(STAGE_TAB_KEY, stageTabId);
  } catch {
    // No sessionStorage: a reload counts as a new tab.
  }
});
// Back from the back/forward cache: the page lives on, so take the id out again.
window.addEventListener("pageshow", () => void takeStoredId());

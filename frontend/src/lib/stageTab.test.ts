import { beforeEach, expect, it, vi } from "vitest";

const load = async () => {
  vi.resetModules();
  return (await import("./stageTab")).stageTabId;
};

beforeEach(() => sessionStorage.clear());

it("gives a duplicated tab, whose original is still open, its own id", async () => {
  const id = await load();
  expect(sessionStorage.length).toBe(0);
  expect(await load()).not.toBe(id);
});

it("keeps the id across a reload", async () => {
  const id = await load();
  sessionStorage.clear();
  // Earlier loads in this file listen too; the last one registered wins.
  window.dispatchEvent(new Event("pagehide"));
  expect(await load()).toBe(id);
});

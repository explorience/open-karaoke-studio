import fs from "fs";
import path from "path";

import {
  isRelative,
  isWebFile,
  MOBILE_ROOT,
  MOBILE_SRC,
  resolveAlias,
  WEB_SRC,
} from "../resolveShared";

const EXTENSIONS = [".ts", ".tsx", "/index.ts", "/index.tsx", ""];

const findFile = (base: string): string | null =>
  EXTENSIONS.map((ext) => base + ext).find(
    (file) => fs.existsSync(file) && fs.statSync(file).isFile(),
  ) ?? null;

/** Everything a file imports at runtime; `import type` disappears. */
function importsOf(file: string): string[] {
  const source = fs
    .readFileSync(file, "utf8")
    .replace(/(import|export)\s+type\s[^;]*;/g, "");
  return [
    ...source.matchAll(/(?:from\s*|import\s*\(?\s*|require\(\s*)"([^"]+)"/g),
  ].map((match) => match[1]);
}

interface Import {
  from: string;
  name: string;
  file: string;
}

/** Every import reachable from this app's screens, web files included. */
function allImports(): Import[] {
  const found: Import[] = [];
  const seen = new Set<string>();
  const queue = fs
    .readdirSync(path.join(MOBILE_ROOT, "app"), { recursive: true })
    .map((name) => path.join(MOBILE_ROOT, "app", String(name)))
    .filter((name) => /\.tsx?$/.test(name));

  for (let file = queue.pop(); file; file = queue.pop()) {
    if (seen.has(file)) continue;
    seen.add(file);
    for (const name of importsOf(file)) {
      const base = isRelative(name)
        ? path.resolve(path.dirname(file), name)
        : resolveAlias(name);
      if (!base) continue; // a package
      const target = findFile(base);
      if (!target)
        throw new Error(`${file} imports ${name}, which isn't there`);
      found.push({ from: file, name, file: target });
      queue.push(target);
    }
  }
  return found;
}

const imports = allImports();
const webFiles = new Set(
  imports.map(({ file }) => file).filter((file) => isWebFile(file)),
);

it("uses this app's version of a file when there is one", () => {
  expect(resolveAlias("@/stores/sessionStore")).toBe(
    path.join(MOBILE_SRC, "stores/sessionStore"),
  );
  expect(resolveAlias("@/stores/presenceStore")).toBe(
    path.join(WEB_SRC, "stores/presenceStore"),
  );
  expect(resolveAlias("sonner")).toBe(path.join(MOBILE_SRC, "lib/toast"));
  expect(resolveAlias("react")).toBeNull();
});

it("shares the web app's hooks and sockets", () => {
  expect(webFiles).toContain(
    path.join(WEB_SRC, "services/sessionWebSocketService.ts"),
  );
  expect(webFiles).toContain(path.join(WEB_SRC, "hooks/api/useSongs.ts"));
});

// A relative import skips the lookup. If it reaches a file this app replaces,
// the app ends up with two copies of a store that don't know of each other.
// Fix it in the web app by importing with "@/" there.
it("never loads the web app's copy of a file this app replaces", () => {
  const doubled = imports
    .filter(({ file, name }) => isWebFile(file) && !name.startsWith("@web/"))
    .filter(({ file }) => {
      const base = path.relative(WEB_SRC, file).replace(/\.tsx?$/, "");
      return findFile(path.join(MOBILE_SRC, base)) !== null;
    })
    .map(({ from, name }) => `${path.relative(MOBILE_ROOT, from)}: ${name}`);
  expect(doubled).toEqual([]);
});

// The screens are this app's own; web components need a browser.
it("shares no web components", () => {
  const components = [...webFiles]
    .filter((file) => file.endsWith(".tsx"))
    .map((file) => path.relative(WEB_SRC, file));
  expect(components).toEqual([]);
});

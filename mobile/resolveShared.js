const fs = require("fs");
const path = require("path");

/**
 * How `@/…` and packages are looked up, shared by Metro and Jest.
 *
 * `@/x` is `mobile/src/x` when that exists and the web app's `frontend/src/x`
 * when it doesn't. The web app's hooks and services use `@/` for their own
 * imports, so they pick up this app's version of anything a phone does
 * differently (the session store, `apiFetch`, …) without knowing about it.
 *
 * tsconfig.json says the same thing in `paths`.
 */
const MOBILE_ROOT = __dirname;
const MOBILE_SRC = path.join(MOBILE_ROOT, "src");
const WEB_SRC = path.resolve(MOBILE_ROOT, "../frontend/src");

/** Packages this app answers for itself, whoever imports them. */
const REPLACED_PACKAGES = {
  sonner: path.join(MOBILE_SRC, "lib/toast"),
};

const EXTENSIONS = [".ts", ".tsx", ".js", ".jsx", ".json"];

function moduleExists(base) {
  return (
    EXTENSIONS.some((ext) => fs.existsSync(base + ext)) ||
    EXTENSIONS.some((ext) => fs.existsSync(path.join(base, `index${ext}`)))
  );
}

/** The absolute path (no extension) behind an alias, or null if it isn't one. */
function resolveAlias(name) {
  if (name in REPLACED_PACKAGES) return REPLACED_PACKAGES[name];
  if (name.startsWith("@web/")) return path.join(WEB_SRC, name.slice(5));
  if (name.startsWith("@/")) {
    const mobile = path.join(MOBILE_SRC, name.slice(2));
    return moduleExists(mobile) ? mobile : path.join(WEB_SRC, name.slice(2));
  }
  return null;
}

const isRelative = (name) => name.startsWith(".") || path.isAbsolute(name);

const isWebFile = (file) => file.startsWith(WEB_SRC + path.sep);

module.exports = {
  MOBILE_ROOT,
  MOBILE_SRC,
  WEB_SRC,
  isRelative,
  isWebFile,
  moduleExists,
  resolveAlias,
};

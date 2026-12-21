const { defineConfig } = require("eslint/config");
const expoConfig = require("eslint-config-expo/flat");

module.exports = defineConfig([
  expoConfig,
  { ignores: ["dist/*", ".expo/*"] },
  {
    files: ["*.js"],
    languageOptions: { globals: { __dirname: "readonly" } },
  },
  {
    // `@/…` is checked by TypeScript, which knows about the web app's folder.
    rules: { "import/no-unresolved": "off" },
  },
]);

const preset = require("jest-expo/jest-preset");

// jest-expo turns tsconfig.json's `paths` into mappings of its own, which know
// neither the overlay nor where a package's code is. jest.resolver.js does it.
const moduleNameMapper = Object.fromEntries(
  Object.entries(preset.moduleNameMapper).filter(([pattern]) =>
    pattern.startsWith("^react-native"),
  ),
);

module.exports = {
  ...preset,
  moduleNameMapper: {
    ...moduleNameMapper,
    // Its default build is an ES module, which Jest can't load.
    "^lucide-react-native$":
      "<rootDir>/node_modules/lucide-react-native/dist/cjs/lucide-react-native.js",
  },
  resolver: "<rootDir>/jest.resolver.js",
  setupFiles: [...preset.setupFiles, "<rootDir>/test/setup.ts"],
};

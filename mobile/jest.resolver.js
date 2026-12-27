const reactNativeResolver = require("@react-native/jest-preset/jest/resolver");

const {
  MOBILE_ROOT,
  isRelative,
  isWebFile,
  resolveAlias,
} = require("./resolveShared");

/** The lookup rules of metro.config.js, for tests. */
module.exports = (request, options) => {
  const aliased = resolveAlias(request);
  if (aliased) return reactNativeResolver(aliased, options);
  if (isWebFile(options.basedir + "/") && !isRelative(request)) {
    return reactNativeResolver(request, {
      ...options,
      basedir: MOBILE_ROOT,
    });
  }
  return reactNativeResolver(request, options);
};

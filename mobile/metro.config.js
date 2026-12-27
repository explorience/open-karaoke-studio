const path = require("path");
const { getDefaultConfig } = require("expo/metro-config");
const {
  MOBILE_ROOT,
  WEB_SRC,
  isRelative,
  isWebFile,
  resolveAlias,
} = require("./resolveShared");

const config = getDefaultConfig(MOBILE_ROOT);

// The web app's source is outside this folder; Metro only reads what it watches.
config.watchFolders = [...(config.watchFolders ?? []), WEB_SRC];

const nextResolver = config.resolver.resolveRequest;

config.resolver.resolveRequest = (context, moduleName, platform) => {
  const resolve = nextResolver ?? context.resolveRequest;

  const aliased = resolveAlias(moduleName);
  if (aliased) return resolve(context, aliased, platform);

  // Packages imported by the web app's files come from this app's
  // node_modules, so there is one React and one query client. It also means
  // the web app's own packages don't need to be installed.
  if (isWebFile(context.originModulePath) && !isRelative(moduleName)) {
    return resolve(
      { ...context, originModulePath: path.join(MOBILE_ROOT, "package.json") },
      moduleName,
      platform,
    );
  }

  return resolve(context, moduleName, platform);
};

module.exports = config;

import log from "loglevel";

const logLevel =
  process.env.EXPO_PUBLIC_LOG_LEVEL || (__DEV__ ? "info" : "warn");

log.setLevel(logLevel as log.LogLevelDesc);

/** The web app's `createLogger`, taking its level from Expo instead of Vite. */
export function createLogger(namespace: string) {
  return log.getLogger(namespace);
}

export const logger = log;

import * as SecureStore from "expo-secure-store";

import { createLogger } from "@/lib/logger";

const logger = createLogger("lib:storage");

/**
 * Small values kept on the phone between launches. All of it goes in the
 * system keystore because the session record holds the device id, which is
 * what proves this phone belongs to the session.
 *
 * A keystore that can't be read (a restored backup, a cleared credential
 * store) counts as empty: the guest types the code again.
 */
export const storage = {
  get(key: string): string | null {
    try {
      return SecureStore.getItem(key);
    } catch (error) {
      logger.warn(`Couldn't read ${key}:`, error);
      return null;
    }
  },

  set(key: string, value: string): void {
    try {
      SecureStore.setItem(key, value);
    } catch (error) {
      logger.warn(`Couldn't save ${key}:`, error);
    }
  },

  remove(key: string): void {
    SecureStore.deleteItemAsync(key).catch((error: unknown) =>
      logger.warn(`Couldn't remove ${key}:`, error),
    );
  },
};

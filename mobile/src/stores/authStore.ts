import { create } from "zustand";

interface AuthState {
  token: string | null;
  user: {
    id: string;
    displayName: string | null;
    isAdmin: boolean;
    isHost: boolean;
    isDemo?: boolean;
  } | null;
  isAuthenticated: boolean;
  logout: () => void;
  expireSession: () => void;
  renewIfDue: () => Promise<void>;
}

/**
 * This app has no accounts: everyone in it is a guest, let in by their
 * session. The web app's shared hooks still ask, so the answer is always
 * "signed out".
 */
export const useAuthStore = create<AuthState>(() => ({
  token: null,
  user: null,
  isAuthenticated: false,
  logout: () => {},
  expireSession: () => {},
  renewIfDue: async () => {},
}));

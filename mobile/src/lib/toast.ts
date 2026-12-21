import { create } from "zustand";

/**
 * The part of `sonner` the web app's shared hooks call, so their messages show
 * here too. Imports of "sonner" are pointed at this file (resolveShared.js);
 * `components/Toaster.tsx` draws it.
 */

export interface ToastOptions {
  /** Milliseconds on screen. */
  duration?: number;
  action?: { label: string; onClick: () => void };
}

export interface ToastMessage extends ToastOptions {
  id: number;
  kind: "plain" | "success" | "error";
  message: string;
}

const DEFAULT_DURATION_MS = 4000;

interface ToastState {
  current: ToastMessage | null;
  dismiss: (id: number) => void;
}

/** One at a time: a phone screen has no room for a stack of them. */
export const useToastStore = create<ToastState>((set) => ({
  current: null,
  dismiss: (id) =>
    set((state) => (state.current?.id === id ? { current: null } : state)),
}));

let nextId = 1;

function show(
  kind: ToastMessage["kind"],
  message: string,
  options: ToastOptions = {},
): number {
  const id = nextId++;
  useToastStore.setState({ current: { ...options, id, kind, message } });
  setTimeout(
    () => useToastStore.getState().dismiss(id),
    options.duration ?? DEFAULT_DURATION_MS,
  );
  return id;
}

export const toast = Object.assign(
  (message: string, options?: ToastOptions) => show("plain", message, options),
  {
    success: (message: string, options?: ToastOptions) =>
      show("success", message, options),
    error: (message: string, options?: ToastOptions) =>
      show("error", message, options),
  },
);

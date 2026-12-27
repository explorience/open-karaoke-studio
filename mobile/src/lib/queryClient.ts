import { AppState } from "react-native";
import { focusManager, QueryClient } from "@tanstack/react-query";

export const queryClient = new QueryClient();

// Coming back to the app refreshes what's on screen, the way coming back to
// the tab does on the web.
AppState.addEventListener("change", (state) =>
  focusManager.setFocused(state === "active"),
);

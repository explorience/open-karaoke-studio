import { fireEvent, render, screen } from "@testing-library/react";
import { beforeAll, describe, expect, it, vi } from "vitest";
import { SearchField } from "./SearchField";

vi.mock("@/hooks/api/useYoutubeMusic", () => ({
  useYoutubeMusicSuggestions: () => ({ data: ["queen one", "queen two"] }),
}));

beforeAll(() => {
  Element.prototype.scrollIntoView = vi.fn();
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
});

const typeQueen = () => {
  const onSearch = vi.fn();
  render(<SearchField query="" onSearch={onSearch} />);
  const input = screen.getByRole("combobox");
  fireEvent.focus(input);
  fireEvent.change(input, { target: { value: "queen" } });
  return { input, onSearch };
};

describe("SearchField", () => {
  it("searches what was typed when no arrow key was pressed", () => {
    const { input, onSearch } = typeQueen();
    fireEvent.keyDown(input, { key: "Enter" });
    expect(onSearch).toHaveBeenCalledWith("queen", "typed");
  });

  it.each([
    [1, "queen one"],
    [2, "queen two"],
  ])("%i down presses pick %s", (presses, picked) => {
    const { input, onSearch } = typeQueen();
    for (let i = 0; i < presses; i++) {
      fireEvent.keyDown(input, { key: "ArrowDown" });
    }
    expect(screen.getByRole("option", { selected: true })).toHaveTextContent(
      picked,
    );
    fireEvent.keyDown(input, { key: "Enter" });
    expect(onSearch).toHaveBeenCalledWith(picked, "picked");
  });
});

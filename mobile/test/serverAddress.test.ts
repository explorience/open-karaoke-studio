import {
  cleanSessionCode,
  normalizeServerUrl,
  parseScannedCode,
} from "@/lib/serverAddress";

describe("parseScannedCode", () => {
  it("reads the server and the code from the TV's address", () => {
    expect(parseScannedCode("https://karaoke.example/join/WXYZ")).toEqual({
      kind: "join",
      serverUrl: "https://karaoke.example",
      code: "WXYZ",
    });
  });

  it("keeps a home network's port, and takes lowercase", () => {
    expect(parseScannedCode("http://192.168.1.20:5193/join/abcd/")).toEqual({
      kind: "join",
      serverUrl: "http://192.168.1.20:5193",
      code: "ABCD",
    });
  });

  it.each(["localhost:5193", "127.0.0.1:5193", "[::1]:5193"])(
    "says so when the TV is on %s, which a phone can't reach",
    (host) => {
      expect(parseScannedCode(`http://${host}/join/WXYZ`)).toEqual({
        kind: "unreachable",
      });
    },
  );

  it.each([
    "WXYZ",
    "https://example.com",
    "https://example.com/join/TOOLONG",
    "https://example.com/other/WXYZ",
    "WIFI:S:home;T:WPA;P:secret;;",
    "mailto:join/WXYZ",
  ])("turns down %s", (data) => {
    expect(parseScannedCode(data)).toEqual({ kind: "other" });
  });
});

describe("normalizeServerUrl", () => {
  it.each([
    ["karaoke.example", "https://karaoke.example"],
    ["karaoke.example/join/WXYZ", "https://karaoke.example"],
    [" https://karaoke.example/ ", "https://karaoke.example"],
    ["192.168.1.20:5193", "http://192.168.1.20:5193"],
    ["media-pc:5193", "http://media-pc:5193"],
    ["media-pc.local", "http://media-pc.local"],
    ["http://karaoke.example:8080", "http://karaoke.example:8080"],
  ])("%s becomes %s", (typed, url) => {
    expect(normalizeServerUrl(typed)).toBe(url);
  });

  it.each(["", "   ", "not an address", "ftp://karaoke.example"])(
    "turns down %j",
    (typed) => {
      expect(normalizeServerUrl(typed)).toBeNull();
    },
  );
});

it("cleans up a typed or pasted code", () => {
  expect(cleanSessionCode(" wx-yz 9q")).toBe("WXYZ");
});

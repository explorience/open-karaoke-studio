import { FakeSocket } from "./fakeSocket";

import { storage } from "@/lib/storage";
import { useToastStore } from "@/lib/toast";
import { useServerStore } from "@/stores/serverStore";
import { JoinRefusedError, useSessionStore } from "@/stores/sessionStore";

const SERVER = "http://192.168.1.20:5193";
const RECORD_KEY = "karaoke-performer-session";
const INFO = {
  session_id: "session-1",
  display_code: "WXYZ",
  is_host: false,
  is_active: true,
  is_demo: false,
  owner_tag: "tag-1",
};

const respond = (status: number, body: unknown = {}) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });

const fetchMock = jest.fn<
  Promise<Response>,
  [string, RequestInit | undefined]
>();

const session = () => useSessionStore.getState();
const join = () => session().joinSession(SERVER, "WXYZ", "Sam");
const storedRecord = () => JSON.parse(storage.get(RECORD_KEY) ?? "null");

// A message on screen would keep its timer running after the tests.
beforeEach(() => jest.useFakeTimers({ doNotFake: ["setImmediate"] }));
afterEach(() => jest.useRealTimers());

beforeEach(() => {
  session().clearSession();
  FakeSocket.all = [];
  fetchMock.mockReset();
  globalThis.fetch = fetchMock as unknown as typeof fetch;
  useServerStore.setState({ serverUrl: null });
  useToastStore.setState({ current: null });
});

afterAll(() => session().clearSession());

describe("joining", () => {
  it("joins at the scanned server and opens the socket as this phone", async () => {
    fetchMock.mockResolvedValue(respond(200, { ...INFO, device_id: "dev-1" }));
    await join();

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe(`${SERVER}/api/sessions/join-by-code`);
    expect(JSON.parse(String(init?.body))).toEqual({
      code: "WXYZ",
      device_type: "performer",
      display_name: "Sam",
    });
    expect(session()).toMatchObject({
      sessionId: "session-1",
      deviceId: "dev-1",
      displayName: "Sam",
      isStageDevice: false,
      isConnecting: false,
    });
    expect(storedRecord()).toMatchObject({
      serverUrl: SERVER,
      sessionId: "session-1",
      deviceId: "dev-1",
    });

    const socket = FakeSocket.to("/ws/session/");
    expect(socket.url).toBe("ws://192.168.1.20:5193/ws/session/session-1");
    socket.open();
    expect(socket.sent[0]).toEqual({
      type: "authenticate",
      device_id: "dev-1",
    });
  });

  it("keeps the server that answered, though the code was wrong", async () => {
    useServerStore.setState({ serverUrl: "https://old.example" });
    fetchMock.mockResolvedValue(respond(404));
    await expect(join()).rejects.toThrow(JoinRefusedError);
    expect(session().sessionId).toBeNull();
    expect(useServerStore.getState().serverUrl).toBe(SERVER);
  });

  it("goes back to the last server when the new one never answered", async () => {
    useServerStore.setState({ serverUrl: "https://old.example" });
    fetchMock.mockRejectedValue(new TypeError("Network request failed"));
    await expect(join()).rejects.toThrow("Network request failed");
    // An action isn't resent: the server may have done it.
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(useServerStore.getState().serverUrl).toBe("https://old.example");
  });
});

describe("coming back", () => {
  const stored = {
    serverUrl: SERVER,
    sessionId: "session-1",
    deviceId: "dev-1",
    displayName: "Sam",
  };
  beforeEach(() => storage.set(RECORD_KEY, JSON.stringify(stored)));

  it("goes back into the stored session with the same device", async () => {
    fetchMock.mockResolvedValue(respond(200, INFO));
    await session().recoverSession();

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe(`${SERVER}/api/sessions/session-1/info`);
    expect(init?.headers).toMatchObject({
      "X-Session-ID": "session-1",
      "X-Device-ID": "dev-1",
    });
    expect(session()).toMatchObject({
      sessionId: "session-1",
      displayName: "Sam",
      isRecovering: false,
    });
  });

  it.each([403, 404, 410])(
    "forgets a session that answers %i",
    async (code) => {
      fetchMock.mockResolvedValue(respond(code));
      await session().recoverSession();
      expect(session()).toMatchObject({
        sessionId: null,
        recoveryFailed: false,
      });
      expect(storedRecord()).toBeNull();
    },
  );

  it("keeps the record when the server is broken", async () => {
    fetchMock.mockResolvedValue(respond(500));
    await session().recoverSession();
    expect(session()).toMatchObject({ sessionId: null, recoveryFailed: true });
    expect(storedRecord()).toEqual(stored);
  });

  it("does nothing on a phone that never joined", async () => {
    storage.remove(RECORD_KEY);
    await session().recoverSession();
    expect(fetchMock).not.toHaveBeenCalled();
    expect(session().isRecovering).toBe(false);
  });
});

describe("in a session", () => {
  let socket: FakeSocket;
  beforeEach(async () => {
    fetchMock.mockResolvedValue(respond(200, { ...INFO, device_id: "dev-1" }));
    await join();
    socket = FakeSocket.to("/ws/session/");
    socket.open();
    fetchMock.mockReset();
  });

  it("leaves with its own credentials, connection or not", async () => {
    fetchMock.mockRejectedValue(new TypeError("Network request failed"));
    await session().leaveSession();
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe(`${SERVER}/api/sessions/session-1/leave`);
    expect(init?.headers).toMatchObject({ "X-Device-ID": "dev-1" });
    expect(session().sessionId).toBeNull();
    expect(storedRecord()).toBeNull();
    expect(socket.readyState).not.toBe(FakeSocket.OPEN);
  });

  it("goes back to joining when the host ends the night", () => {
    socket.receive({ type: "session_ended", reason: "ended_by_host" });
    expect(session().sessionId).toBeNull();
    expect(storedRecord()).toBeNull();
    expect(useToastStore.getState().current?.message).toBe(
      "The host ended the session",
    );
  });

  it("checks before believing a refused socket", async () => {
    fetchMock.mockResolvedValue(respond(200, INFO));
    socket.receive({ type: "auth_failed", reason: "not_a_member" });
    await new Promise(setImmediate);
    expect(session().sessionId).toBe("session-1");
    expect(FakeSocket.to("/ws/session/")).not.toBe(socket);

    fetchMock.mockResolvedValue(respond(403));
    FakeSocket.to("/ws/session/").receive({
      type: "auth_failed",
      reason: "not_a_member",
    });
    await new Promise(setImmediate);
    expect(session().sessionId).toBeNull();
  });
});

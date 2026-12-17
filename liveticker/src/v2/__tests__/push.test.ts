import { afterEach, describe, expect, it, vi } from "vitest";

import {
  CONFIG_URL,
  READY_TIMEOUT_MS,
  DEFAULT_PREFERENCES,
  PREFERENCES_KEY,
  SUBSCRIPTIONS_URL,
  UNSUBSCRIBE_URL,
  clearPreferences,
  currentSubscription,
  fetchPushConfig,
  isIosNeedingInstall,
  isStandalone,
  loadPreferences,
  permissionState,
  removeSubscription,
  saveSubscription,
  storePreferences,
  subscribeToPush,
  subscriptionPayload,
  unsubscribeFromPush,
  urlBase64ToUint8Array,
} from "../push";

const VAPID =
  "BEl62iUYgUivxIkv69yViEuiBIa-Ib9-SkvMeAtA3LFgDzkrxZJjSgSnfckjBJuBkr3qBUYIHBQFLXYp5Nksh8U";

function jsonResponse(ok: boolean, payload: unknown = {}) {
  return { ok, status: ok ? 200 : 500, json: async () => payload };
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("permissionState", () => {
  function windowWith(overrides: Record<string, unknown>) {
    return { ...window, ...overrides } as unknown as Window & typeof globalThis;
  }

  it("is unsupported without the Notification API", () => {
    expect(
      permissionState(
        windowWith({ Notification: undefined }),
        { serviceWorker: {}, PushManager: class {} } as unknown as Navigator,
      ),
    ).toBe("unsupported");
  });

  it("is unsupported without a service worker", () => {
    expect(
      permissionState(
        windowWith({ Notification: { permission: "granted" }, PushManager: class {} }),
        {} as Navigator,
      ),
    ).toBe("unsupported");
  });

  it("is unsupported without PushManager", () => {
    expect(
      permissionState(
        windowWith({ Notification: { permission: "granted" } }),
        { serviceWorker: {} } as unknown as Navigator,
      ),
    ).toBe("unsupported");
  });

  it("reports the Notification permission when everything exists", () => {
    const win = windowWith({
      Notification: { permission: "denied" },
      PushManager: class {},
    });

    expect(
      permissionState(win, { serviceWorker: {} } as unknown as Navigator),
    ).toBe("denied");
  });
});

describe("isStandalone", () => {
  it("is true in the app display mode", () => {
    vi.stubGlobal("matchMedia", vi.fn(() => ({ matches: true })));

    expect(isStandalone()).toBe(true);
  });

  it("is true when iOS reports the home-screen app", () => {
    vi.stubGlobal("matchMedia", vi.fn(() => ({ matches: false })));

    expect(isStandalone(window, { standalone: true } as unknown as Navigator)).toBe(
      true,
    );
  });

  it("is false in a normal browser tab", () => {
    vi.stubGlobal("matchMedia", vi.fn(() => ({ matches: false })));

    expect(isStandalone()).toBe(false);
  });
});

describe("isIosNeedingInstall", () => {
  it("matches iPhone/iPad user agents only", () => {
    expect(isIosNeedingInstall("Mozilla iPhone Safari", false)).toBe(true);
    expect(isIosNeedingInstall("Mozilla iPhone Safari", true)).toBe(false);
    expect(isIosNeedingInstall("Mozilla Android", false)).toBe(false);
    expect(isIosNeedingInstall("Mozilla iPad Safari", false)).toBe(true);
  });
});

describe("urlBase64ToUint8Array", () => {
  it("decodes a VAPID key to 65 bytes", () => {
    const bytes = urlBase64ToUint8Array(VAPID);

    expect(bytes).toHaveLength(65);
    expect(bytes[0]).toBe(4);
  });

  it("decodes padding-free url-safe input", () => {
    expect(Array.from(urlBase64ToUint8Array("AQID"))).toEqual([1, 2, 3]);
  });

  it("decodes the empty string to no bytes", () => {
    expect(urlBase64ToUint8Array("")).toHaveLength(0);
  });
});

describe("API calls", () => {
  it("reads the push config", async () => {
    const fetchMock = vi.fn(async () =>
      jsonResponse(true, { enabled: true, vapid_public_key: "key" }),
    );

    await expect(fetchPushConfig(fetchMock as unknown as typeof fetch)).resolves.toEqual(
      { enabled: true, vapid_public_key: "key" },
    );
    expect(fetchMock).toHaveBeenCalledWith(
      CONFIG_URL,
      expect.objectContaining({ headers: { Accept: "application/json" } }),
    );
  });

  it("rejects a failed config", async () => {
    const fetchMock = vi.fn(async () => jsonResponse(false));

    await expect(
      fetchPushConfig(fetchMock as unknown as typeof fetch),
    ).rejects.toThrow("500");
  });

  it("posts a subscription", async () => {
    const fetchMock = vi.fn(async () => jsonResponse(true));

    await saveSubscription(
      {
        endpoint: "https://push.example.com/x",
        keys: { p256dh: "a", auth: "b" },
        team_ids: [1],
        preferences: DEFAULT_PREFERENCES,
      },
      fetchMock as unknown as typeof fetch,
    );

    expect(fetchMock).toHaveBeenCalledWith(
      SUBSCRIPTIONS_URL,
      expect.objectContaining({ method: "POST" }),
    );
  });

  it("rejects a failed subscription save", async () => {
    const fetchMock = vi.fn(async () => jsonResponse(false));

    await expect(
      saveSubscription(
        {
          endpoint: "https://push.example.com/x",
          keys: { p256dh: "a", auth: "b" },
          team_ids: [],
          preferences: DEFAULT_PREFERENCES,
        },
        fetchMock as unknown as typeof fetch,
      ),
    ).rejects.toThrow("500");
  });

  it("posts an unsubscribe", async () => {
    const fetchMock = vi.fn(async () => jsonResponse(true));

    await removeSubscription(
      "https://push.example.com/x",
      fetchMock as unknown as typeof fetch,
    );

    expect(fetchMock).toHaveBeenCalledWith(
      UNSUBSCRIBE_URL,
      expect.objectContaining({
        body: JSON.stringify({ endpoint: "https://push.example.com/x" }),
      }),
    );
  });

  it("rejects a failed unsubscribe", async () => {
    const fetchMock = vi.fn(async () => jsonResponse(false));

    await expect(
      removeSubscription("https://push.example.com/x", fetchMock as unknown as typeof fetch),
    ).rejects.toThrow("500");
  });
});

describe("browser subscription plumbing", () => {
  function stubServiceWorker(ready: unknown) {
    Object.defineProperty(navigator, "serviceWorker", {
      configurable: true,
      value: ready,
    });
  }

  afterEach(() => {
    delete (navigator as { serviceWorker?: unknown }).serviceWorker;
    vi.useRealTimers();
  });

  it("has no current subscription without a service worker", async () => {
    await expect(currentSubscription()).resolves.toBeNull();
  });

  it("reads the current subscription from the registration", async () => {
    const subscription = { endpoint: "https://push.example.com/x" };
    stubServiceWorker({
      ready: Promise.resolve({
        pushManager: { getSubscription: vi.fn(async () => subscription) },
      }),
    });

    await expect(currentSubscription()).resolves.toBe(subscription);
  });

  it("gives up when the worker never becomes ready", async () => {
    vi.useFakeTimers();
    stubServiceWorker({ ready: new Promise(() => {}) });

    const pending = currentSubscription();
    const expectation = expect(pending).rejects.toThrow("service worker not ready");
    await vi.advanceTimersByTimeAsync(READY_TIMEOUT_MS);
    await expectation;
  });

  it("subscribes with the VAPID key", async () => {
    const subscribe = vi.fn(async () => ({ endpoint: "https://push.example.com/x" }));
    stubServiceWorker({
      ready: Promise.resolve({ pushManager: { subscribe } }),
    });

    await subscribeToPush(VAPID);

    const options = (
      subscribe.mock.calls[0] as unknown as [
        { userVisibleOnly: boolean; applicationServerKey: Uint8Array },
      ]
    )[0];
    expect(options.userVisibleOnly).toBe(true);
    expect(options.applicationServerKey).toHaveLength(65);
  });

  it("unsubscribes the given subscription", async () => {
    const unsubscribe = vi.fn(async () => true);

    await unsubscribeFromPush({ unsubscribe } as unknown as PushSubscription);

    expect(unsubscribe).toHaveBeenCalled();
  });
});

describe("subscriptionPayload", () => {
  it("carries the endpoint, keys and stored preferences", () => {
    const payload = subscriptionPayload(
      { endpoint: "https://push.example.com/x", keys: { p256dh: "a", auth: "b" } },
      { teamIds: [3, 1], preferences: DEFAULT_PREFERENCES },
    );

    expect(payload).toEqual({
      endpoint: "https://push.example.com/x",
      keys: { p256dh: "a", auth: "b" },
      team_ids: [3, 1],
      preferences: DEFAULT_PREFERENCES,
    });
  });

  it("tolerates a browser that omits endpoint or keys", () => {
    const payload = subscriptionPayload({}, {
      teamIds: [],
      preferences: DEFAULT_PREFERENCES,
    });

    expect(payload.endpoint).toBe("");
    expect(payload.keys).toEqual({});
  });
});

describe("device preferences", () => {
  function fakeStorage(overrides: Partial<Storage> = {}): Storage {
    return {
      getItem: vi.fn(() => null),
      setItem: vi.fn(),
      removeItem: vi.fn(),
      ...overrides,
    } as unknown as Storage;
  }

  it("reads empty preferences when nothing is stored", () => {
    expect(loadPreferences(fakeStorage())).toEqual({
      teamIds: [],
      preferences: DEFAULT_PREFERENCES,
    });
  });

  it("reads stored preferences", () => {
    const stored = { teamIds: [2], preferences: { ...DEFAULT_PREFERENCES, final: false } };

    expect(
      loadPreferences(fakeStorage({ getItem: () => JSON.stringify(stored) })),
    ).toEqual(stored);
  });

  it("fills missing fields of an older stored value", () => {
    expect(
      loadPreferences(fakeStorage({ getItem: () => JSON.stringify({ teamIds: [2] }) })),
    ).toEqual({ teamIds: [2], preferences: DEFAULT_PREFERENCES });
  });

  it("defaults a stored value without team ids", () => {
    expect(
      loadPreferences(
        fakeStorage({ getItem: () => JSON.stringify({ preferences: DEFAULT_PREFERENCES }) }),
      ),
    ).toEqual({ teamIds: [], preferences: DEFAULT_PREFERENCES });
  });

  it("drops a stored value whose team ids are not an array", () => {
    expect(
      loadPreferences(
        fakeStorage({ getItem: () => JSON.stringify({ teamIds: "1,2" }) }),
      ).teamIds,
    ).toEqual([]);
  });

  it("drops non-numeric team ids", () => {
    expect(
      loadPreferences(
        fakeStorage({ getItem: () => JSON.stringify({ teamIds: [1, "x", 2] }) }),
      ).teamIds,
    ).toEqual([1, 2]);
  });

  it("ignores a preferences value that is not an object", () => {
    expect(
      loadPreferences(
        fakeStorage({ getItem: () => JSON.stringify({ preferences: "all" }) }),
      ).preferences,
    ).toEqual(DEFAULT_PREFERENCES);
  });

  it("ignores non-boolean switches", () => {
    expect(
      loadPreferences(
        fakeStorage({
          getItem: () =>
            JSON.stringify({ preferences: { final: "off", kickoff: false } }),
        }),
      ).preferences,
    ).toEqual({ ...DEFAULT_PREFERENCES, final: true, kickoff: false });
  });

  it("reads empty preferences from broken JSON", () => {
    expect(loadPreferences(fakeStorage({ getItem: () => "{" }))).toEqual({
      teamIds: [],
      preferences: DEFAULT_PREFERENCES,
    });
  });

  it("stores preferences under one key", () => {
    const storage = fakeStorage();
    const stored = { teamIds: [1], preferences: DEFAULT_PREFERENCES };

    storePreferences(stored, storage);

    expect(storage.setItem).toHaveBeenCalledWith(
      PREFERENCES_KEY,
      JSON.stringify(stored),
    );
  });

  it("swallows a blocked storage on write and on clear", () => {
    const storage = fakeStorage({
      setItem: () => {
        throw new Error("quota");
      },
      removeItem: () => {
        throw new Error("blocked");
      },
    });

    expect(() =>
      storePreferences({ teamIds: [], preferences: DEFAULT_PREFERENCES }, storage),
    ).not.toThrow();
    expect(() => clearPreferences(storage)).not.toThrow();
  });

  it("clears the stored preferences", () => {
    const storage = fakeStorage();

    clearPreferences(storage);

    expect(storage.removeItem).toHaveBeenCalledWith(PREFERENCES_KEY);
  });
});

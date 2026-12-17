/**
 * Executes the real worker template against a fake worker global.
 *
 * The Django tests can only inspect the rendered source; this test runs it, so
 * a dead handler (an install that writes nothing, a navigation that never
 * responds, a cached live score) fails here instead of in a fan's browser.
 */
import { afterEach, describe, expect, it, vi } from "vitest";

// Loaded raw: vitest transforms the same file Django serves, with no node
// types needed (the project has none).
import TEMPLATE from "../../../static/liveticker/v2/sw.js?raw";

const ORIGIN = "https://liveticker.test";
const APP_SHELL = "/static/liveticker/v2/app-shell.html";
const OFFLINE = "/static/liveticker/v2/offline.html";
const BUNDLE = "/static/liveticker/v2/js/liveticker-v2.js";
const CSS = "/static/liveticker/v2/js/liveticker-v2-style.css";
const MANIFEST = "/static/liveticker/v2/manifest.webmanifest";
const RESULT_CARD = "/liveticker/v2/result-card/42.png";
const STREAM = "/api/liveticker/stream/";
const VERSION = "6.23.0-abc123def456";
const PRECACHE_PATHS = [APP_SHELL, OFFLINE, MANIFEST, CSS, BUNDLE];

interface FakeResponse {
  readonly url: string;
  readonly ok: boolean;
  readonly type: string;
  clone(): FakeResponse;
}

interface FakeRequest {
  readonly method: string;
  readonly mode: string;
  readonly url: string;
}

interface FetchInit {
  readonly cache?: string;
  readonly signal?: AbortSignal;
}

type FetchCall = (
  input: string | FakeRequest,
  init?: FetchInit,
) => Promise<FakeResponse>;

interface WorkerEvent {
  request?: FakeRequest;
  data?: { json(): unknown };
  notification?: { close(): void; data?: { url?: string } };
  oldSubscription?: { options: { applicationServerKey?: Uint8Array } };
  respondWith?: (response: Promise<unknown>) => void;
  waitUntil?: (promise: Promise<unknown>) => void;
}

type WorkerListener = (event: WorkerEvent) => void;

function requestPath(input: string | FakeRequest): string {
  const url = typeof input === "string" ? input : input.url;
  return new URL(url, ORIGIN).pathname;
}

function responseFor(input: string | FakeRequest): FakeResponse {
  const response: FakeResponse = {
    url: requestPath(input),
    ok: true,
    type: "basic",
    clone: () => response,
  };
  return response;
}

function renderWorker(precache: string[]): string {
  const values: Record<string, string> = {
    cache_version: VERSION,
    app_scope: "/liveticker/v2/",
    static_prefix: "/static/liveticker/v2/",
    app_shell_url: APP_SHELL,
    offline_url: OFFLINE,
    result_card_prefix: "/liveticker/v2/result-card/",
    "precache_urls|safe": JSON.stringify(precache),
  };
  const body = TEMPLATE.replace(
    /\{\{\s*([a-z_|]+)\s*\}\}/g,
    (match: string, key: string) => {
      const value = values[key];
      if (value === undefined) {
        throw new Error(`unrendered worker placeholder: ${match}`);
      }
      return value;
    },
  );
  if (body.includes("{{")) {
    throw new Error("worker template has unrendered placeholders");
  }
  return body;
}

interface FakeCache {
  put(request: string | FakeRequest, response: FakeResponse): Promise<void>;
  match(request: string | FakeRequest): Promise<FakeResponse | undefined>;
  keys(): Promise<FakeRequest[]>;
  delete(request: string | FakeRequest): Promise<boolean>;
}

function createCaches(failWrites: boolean) {
  const store = new Map<string, Map<string, FakeResponse>>();

  function entries(name: string): Map<string, FakeResponse> {
    let cache = store.get(name);
    if (cache === undefined) {
      cache = new Map();
      store.set(name, cache);
    }
    return cache;
  }

  return {
    store,
    async open(name: string): Promise<FakeCache> {
      const cache = entries(name);
      return {
        async put(request, response) {
          if (failWrites) {
            throw new Error("QuotaExceededError");
          }
          cache.set(requestPath(request), response);
        },
        async match(request) {
          return cache.get(requestPath(request));
        },
        async keys() {
          // Insertion order, like a real Cache.
          return [...cache.keys()].map((path) => ({
            method: "GET",
            mode: "cors",
            url: `${ORIGIN}${path}`,
          }));
        },
        async delete(request) {
          return cache.delete(requestPath(request));
        },
      };
    },
    async keys(): Promise<string[]> {
      return [...store.keys()];
    },
    async delete(name: string): Promise<boolean> {
      return store.delete(name);
    },
  };
}

function createWorker(
  options: { precache?: string[]; fetch?: FetchCall; failWrites?: boolean } = {},
) {
  const listeners = new Map<string, WorkerListener>();
  const caches = createCaches(options.failWrites ?? false);
  const fetchMock = vi.fn(
    options.fetch ??
      ((input: string | FakeRequest) => Promise.resolve(responseFor(input))),
  );
  const shown: { title: string; options: Record<string, unknown> }[] = [];
  const opened: string[] = [];
  let windows: { url: string; focus: () => Promise<void> }[] = [];
  const subscribe = vi.fn(async () => ({ endpoint: "renewed" }));
  const self = {
    location: { origin: ORIGIN },
    registration: {
      showNotification: vi.fn(
        async (title: string, notificationOptions: Record<string, unknown>) => {
          shown.push({ title, options: notificationOptions });
        },
      ),
      pushManager: { subscribe },
    },
    clients: {
      claim: vi.fn(() => Promise.resolve()),
      matchAll: vi.fn(async () => windows),
      openWindow: vi.fn(async (url: string) => {
        opened.push(url);
      }),
    },
    skipWaiting: vi.fn(() => Promise.resolve()),
    addEventListener: (type: string, listener: WorkerListener) => {
      listeners.set(type, listener);
    },
  };

  const body = renderWorker(options.precache ?? PRECACHE_PATHS);
  // `new Function` is the point: it executes the file the server renders.
  const factory = new Function("self", "caches", "fetch", "Response", body);
  factory(self, caches, fetchMock, Response);

  function listener(type: string): WorkerListener {
    const registered = listeners.get(type);
    if (registered === undefined) {
      throw new Error(`worker did not register a "${type}" listener`);
    }
    return registered;
  }

  async function runWaitUntil(type: string, event: WorkerEvent): Promise<void> {
    const waits: Promise<unknown>[] = [];
    listener(type)({
      ...event,
      waitUntil: (promise) => waits.push(promise),
    });
    await Promise.all(waits);
  }

  return {
    caches,
    fetchMock,
    self,
    precacheName: `liveticker-v2-precache-${VERSION}`,
    runtimeName: `liveticker-v2-runtime-${VERSION}`,
    runInstall: () => runWaitUntil("install", {}),
    runActivate: () => runWaitUntil("activate", {}),
    shown,
    opened,
    subscribe,
    setWindows: (next: { url: string; focus: () => Promise<void> }[]) => {
      windows = next;
    },
    runPush: (data?: { json(): unknown }) => runWaitUntil("push", { data }),
    runNotificationClick: (notification: {
      close(): void;
      data?: { url?: string };
    }) => runWaitUntil("notificationclick", { notification }),
    runPushSubscriptionChange: (oldSubscription?: {
      options: { applicationServerKey?: Uint8Array };
    }) => runWaitUntil("pushsubscriptionchange", { oldSubscription }),
    dispatchFetch(request: FakeRequest): Promise<unknown> | undefined {
      let responded: Promise<unknown> | undefined;
      listener("fetch")({
        request,
        respondWith: (promise) => {
          responded = promise;
        },
      });
      return responded;
    },
  };
}

function navigation(url: string): FakeRequest {
  return { method: "GET", mode: "navigate", url };
}

function asset(path: string): FakeRequest {
  return { method: "GET", mode: "cors", url: `${ORIGIN}${path}` };
}

describe("rendered service worker", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("installs the app shell, bundle and stylesheet into its own precache", async () => {
    const worker = createWorker();

    await worker.runInstall();

    const entries = worker.caches.store.get(worker.precacheName);
    expect(entries).toBeDefined();
    for (const path of PRECACHE_PATHS) {
      expect(entries?.has(path)).toBe(true);
    }
    // The snapshot bypasses the HTTP cache.
    expect(worker.fetchMock).toHaveBeenCalledWith(APP_SHELL, { cache: "reload" });
    expect(worker.self.skipWaiting).toHaveBeenCalled();
  });

  it("does not intercept POSTs", () => {
    const worker = createWorker();

    expect(
      worker.dispatchFetch({
        method: "POST",
        mode: "cors",
        url: `${ORIGIN}/liveticker/v2/`,
      }),
    ).toBeUndefined();
  });

  it("never intercepts the API or the SSE stream", () => {
    const worker = createWorker();

    expect(
      worker.dispatchFetch(asset("/api/liveticker/games/")),
    ).toBeUndefined();
    expect(worker.dispatchFetch(asset(STREAM))).toBeUndefined();
    expect(worker.caches.store.get(worker.runtimeName)?.size ?? 0).toBe(0);
  });

  it("never caches the per-game result card", () => {
    const worker = createWorker();

    expect(worker.dispatchFetch(asset(RESULT_CARD))).toBeUndefined();
    // Even a navigation to it must not be answered with the app shell.
    expect(worker.dispatchFetch(navigation(`${ORIGIN}${RESULT_CARD}`))).toBeUndefined();
    expect(worker.caches.store.get(worker.runtimeName)?.size ?? 0).toBe(0);
  });

  it("answers an offline navigation with the app shell", async () => {
    const worker = createWorker();
    await worker.runInstall();
    worker.fetchMock.mockRejectedValue(new Error("offline"));

    const result = await worker.dispatchFetch(
      navigation(`${ORIGIN}/liveticker/v2/`),
    );

    expect(result).toEqual(expect.objectContaining({ url: APP_SHELL }));
  });

  it("treats /liveticker/v2 without a trailing slash as a navigation", async () => {
    const worker = createWorker();
    await worker.runInstall();
    worker.fetchMock.mockRejectedValue(new Error("offline"));

    const result = await worker.dispatchFetch(
      navigation(`${ORIGIN}/liveticker/v2`),
    );

    expect(result).toEqual(expect.objectContaining({ url: APP_SHELL }));
  });

  it("leaves another app's navigation alone", () => {
    const worker = createWorker();

    expect(
      worker.dispatchFetch(navigation(`${ORIGIN}/gamedays/`)),
    ).toBeUndefined();
  });

  it("falls back to the shell once the navigation timeout aborts the fetch", async () => {
    vi.useFakeTimers();
    const worker = createWorker({
      fetch: (_input, init) =>
        new Promise((_resolve, reject) => {
          init?.signal?.addEventListener("abort", () =>
            reject(new Error("aborted")),
          );
        }),
    });
    const cache = await worker.caches.open(worker.precacheName);
    await cache.put(APP_SHELL, responseFor(APP_SHELL));

    const pending = worker.dispatchFetch(navigation(`${ORIGIN}/liveticker/v2/`));
    await vi.advanceTimersByTimeAsync(4000);

    expect(await pending).toEqual(expect.objectContaining({ url: APP_SHELL }));
  });

  it("drops old caches on activate and claims the clients", async () => {
    const worker = createWorker();
    await worker.runInstall();
    const old = await worker.caches.open("liveticker-v2-precache-old");
    await old.put(BUNDLE, responseFor(BUNDLE));

    await worker.runActivate();

    expect(worker.caches.store.has("liveticker-v2-precache-old")).toBe(false);
    expect(worker.caches.store.has(worker.precacheName)).toBe(true);
    expect(worker.self.clients.claim).toHaveBeenCalled();
  });

  it("serves a static asset from the network and caches it for offline", async () => {
    const worker = createWorker();

    const online = await worker.dispatchFetch(asset(BUNDLE));
    expect(online).toEqual(expect.objectContaining({ url: BUNDLE }));
    expect(worker.caches.store.get(worker.runtimeName)?.has(BUNDLE)).toBe(true);

    worker.fetchMock.mockRejectedValue(new Error("offline"));
    const offline = await worker.dispatchFetch(asset(BUNDLE));

    expect(offline).toEqual(expect.objectContaining({ url: BUNDLE }));
  });

  it("falls back to the install snapshot when the runtime cache is cold", async () => {
    const worker = createWorker();
    await worker.runInstall();
    worker.fetchMock.mockRejectedValue(new Error("offline"));

    const result = await worker.dispatchFetch(asset(CSS));

    expect(result).toEqual(expect.objectContaining({ url: CSS }));
  });

  it("returns a good static response even when the cache write fails", async () => {
    const worker = createWorker({ failWrites: true });

    await worker.runInstall();
    const result = await worker.dispatchFetch(asset(BUNDLE));

    expect(result).toEqual(expect.objectContaining({ url: BUNDLE }));
  });

  it("leaves non-app statics to the browser", () => {
    const worker = createWorker();

    expect(
      worker.dispatchFetch(asset("/static/scorecard_v2/js/scorecard_v2.js")),
    ).toBeUndefined();
    expect(worker.caches.store.get(worker.runtimeName)?.size ?? 0).toBe(0);
  });
});

describe("fan push handlers", () => {
  it("shows a notification from the push payload", async () => {
    const worker = createWorker();

    await worker.runPush({
      json: () => ({
        title: "BBS 20:14 VAN",
        body: "Touchdown · Spieltag",
        tag: "game-1-touchdown",
        url: "https://liveticker.test/liveticker/v2/gameday/2/game/1/",
        icon: "https://liveticker.test/icon.png",
      }),
    });

    expect(worker.shown).toEqual([
      {
        title: "BBS 20:14 VAN",
        options: {
          body: "Touchdown · Spieltag",
          tag: "game-1-touchdown",
          icon: "https://liveticker.test/icon.png",
          data: {
            url: "https://liveticker.test/liveticker/v2/gameday/2/game/1/",
          },
        },
      },
    ]);
  });

  it("falls back to defaults for malformed JSON", async () => {
    const worker = createWorker();

    await worker.runPush({
      json: () => {
        throw new Error("not json");
      },
    });

    expect(worker.shown[0].title).toBe("Liveticker");
    expect(worker.shown[0].options.data).toEqual({ url: "/liveticker/v2/" });
  });

  it("falls back for a missing or non-object payload", async () => {
    const worker = createWorker();

    await worker.runPush(undefined);
    await worker.runPush({ json: () => "oops" });

    expect(worker.shown).toHaveLength(2);
    expect(worker.shown[1].title).toBe("Liveticker");
  });

  it("focuses an open ticker window on click", async () => {
    const worker = createWorker();
    const focus = vi.fn(async () => undefined);
    const target = `${ORIGIN}/liveticker/v2/gameday/2/game/1/`;
    worker.setWindows([{ url: target, focus }]);
    const close = vi.fn();

    await worker.runNotificationClick({ close, data: { url: target } });

    expect(close).toHaveBeenCalled();
    expect(focus).toHaveBeenCalled();
    expect(worker.opened).toEqual([]);
  });

  it("opens the deep link when no window matches", async () => {
    const worker = createWorker();
    const target = `${ORIGIN}/liveticker/v2/gameday/2/game/1/`;
    worker.setWindows([{ url: `${ORIGIN}/other`, focus: vi.fn() }]);

    await worker.runNotificationClick({ close: vi.fn(), data: { url: target } });

    expect(worker.opened).toEqual([target]);
  });

  it("clamps an external notification url to the app scope", async () => {
    const worker = createWorker();

    await worker.runNotificationClick({
      close: vi.fn(),
      data: { url: "https://evil.example/phish" },
    });

    expect(worker.opened).toEqual([`${ORIGIN}/liveticker/v2/`]);
  });

  it("clamps a same-origin url outside the app scope", async () => {
    const worker = createWorker();

    await worker.runNotificationClick({
      close: vi.fn(),
      data: { url: `${ORIGIN}/gamedays/` },
    });

    expect(worker.opened).toEqual([`${ORIGIN}/liveticker/v2/`]);
  });

  it("clamps an unparseable notification url", async () => {
    const worker = createWorker();

    await worker.runNotificationClick({
      close: vi.fn(),
      data: { url: "http://[" },
    });

    expect(worker.opened).toEqual([`${ORIGIN}/liveticker/v2/`]);
  });

  it("opens the app scope when the notification carries no url", async () => {
    const worker = createWorker();

    await worker.runNotificationClick({ close: vi.fn() });

    expect(worker.opened).toEqual([`${ORIGIN}/liveticker/v2/`]);
  });

  it("renews a changed subscription with the old key", async () => {
    const worker = createWorker();
    const applicationServerKey = new Uint8Array([4, 1, 2]);

    await worker.runPushSubscriptionChange({
      options: { applicationServerKey },
    });

    expect(worker.subscribe).toHaveBeenCalledWith({
      userVisibleOnly: true,
      applicationServerKey,
    });
  });

  it("tolerates a change without an old subscription", async () => {
    const worker = createWorker();

    await worker.runPushSubscriptionChange(undefined);

    expect(worker.subscribe).toHaveBeenCalledWith({
      userVisibleOnly: true,
      applicationServerKey: undefined,
    });
  });

  it("tolerates a failed renewal", async () => {
    const worker = createWorker();
    worker.subscribe.mockRejectedValueOnce(new Error("offline"));

    await expect(
      worker.runPushSubscriptionChange(undefined),
    ).resolves.toBeUndefined();
  });
});

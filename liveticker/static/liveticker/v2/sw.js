/*
 * LeagueSphere Liveticker v2 service worker.
 *
 * Served by liveticker.views.LivetickerV2ServiceWorkerView from
 * /liveticker/v2/sw.js, so the scope is exactly this app. Django renders the
 * cache version and the precache list into it (see liveticker/views.py --
 * precache_assets() is the single source of truth, tests/test_pwa.py checks
 * every entry resolves and src/v2/__tests__/swWorker.test.ts executes this
 * file against a fake worker global).
 *
 * Cache policy, on purpose:
 *   - navigations: network first (4 s timeout), then the static app shell so
 *     the ticker still opens with a message instead of a browser error. The
 *     Django-rendered page carries server data and is never stored.
 *   - /static/liveticker/v2/**: network first, runtime cache fallback, then
 *     the install-time precache. The bundle name is fixed by
 *     vite.config.v2.mjs, so cache-first would pin a stale build.
 *   - /api/**: never touched. The polling API and the SSE stream are live
 *     data; a cached score would be a lie.
 *   - /liveticker/v2/result-card/**.png: never touched. One URL per game
 *     whose image changes while the game runs.
 *   - non-GET: not intercepted.
 *
 * It also owns the fan push (F2.4): a push shows a notification, a click
 * focuses the app or opens the deep link, and an invalidated subscription is
 * renewed. The payload is rendered by the server and treated as untrusted.
 *
 * Two caches: the install snapshot survives everything, the runtime cache
 * holds what this deploy served and is dropped when the version changes.
 */

const CACHE_PREFIX = "liveticker-v2-";
const PRECACHE_PREFIX = CACHE_PREFIX + "precache-";
const RUNTIME_PREFIX = CACHE_PREFIX + "runtime-";
const CACHE_VERSION = "{{ cache_version }}";
const PRECACHE_NAME = PRECACHE_PREFIX + CACHE_VERSION;
const RUNTIME_NAME = RUNTIME_PREFIX + CACHE_VERSION;

const APP_SCOPE = "{{ app_scope }}";
const APP_SCOPE_BARE = APP_SCOPE.replace(/\/+$/, "");
const STATIC_PREFIX = "{{ static_prefix }}";
const APP_SHELL_URL = "{{ app_shell_url }}";
const OFFLINE_URL = "{{ offline_url }}";
const RESULT_CARD_PREFIX = "{{ result_card_prefix }}";
const NAVIGATION_TIMEOUT_MS = 4000;
const PRECACHE_URLS = {{ precache_urls|safe }};

self.addEventListener("install", (event) => {
  event.waitUntil(
    (async () => {
      const cache = await caches.open(PRECACHE_NAME);
      // One missing asset must not kill the install, so every URL is fetched
      // on its own. `cache: "reload"` bypasses the HTTP cache: the snapshot is
      // what this deploy actually serves, not yesterday's CDN copy.
      await Promise.allSettled(
        PRECACHE_URLS.map(async (url) => {
          try {
            const response = await fetch(url, { cache: "reload" });
            if (!response.ok) {
              return;
            }
            await cache.put(url, response);
          } catch (error) {
            // Keep the other assets: a partially complete shell still boots.
          }
        }),
      );
      await self.skipWaiting();
    })(),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      const keys = await caches.keys();
      await Promise.all(
        keys
          .filter(
            (key) =>
              key.startsWith(CACHE_PREFIX) &&
              key !== PRECACHE_NAME &&
              key !== RUNTIME_NAME,
          )
          .map((key) => caches.delete(key)),
      );
      await self.clients.claim();
    })(),
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") {
    return;
  }

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) {
    return;
  }

  // Live match data belongs to the network, never to a cache.
  if (url.pathname.startsWith("/api/")) {
    return;
  }

  // A result card is a per-game image behind a stable URL.
  if (url.pathname.startsWith(RESULT_CARD_PREFIX)) {
    return;
  }

  if (request.mode === "navigate") {
    // Only the app's own pages get the offline shell -- another app's page
    // must never be answered with ours.
    if (isAppPath(url.pathname)) {
      event.respondWith(networkFirstNavigation(request));
    }
    return;
  }

  if (url.pathname.startsWith(STATIC_PREFIX)) {
    event.respondWith(networkFirstStatic(request));
  }
});

function isAppPath(pathname) {
  // `/liveticker/v2` without the trailing slash is the same page: Django
  // redirects it, and that redirect must not be answered by another app.
  return pathname === APP_SCOPE_BARE || pathname.startsWith(APP_SCOPE);
}

async function networkFirstNavigation(request) {
  try {
    return await fetchWithTimeout(request, NAVIGATION_TIMEOUT_MS);
  } catch (error) {
    const shell = await matchPrecache(APP_SHELL_URL);
    if (shell) {
      return shell;
    }
    // Shell unavailable (its install fetch failed): the explanatory page is
    // better than a browser error.
    const offline = await matchPrecache(OFFLINE_URL);
    if (offline) {
      return offline;
    }
    return Response.error();
  }
}

async function networkFirstStatic(request) {
  let response;
  try {
    response = await fetch(request);
  } catch (error) {
    const cached =
      (await matchRuntime(request)) || (await matchPrecache(request));
    if (cached) {
      return cached;
    }
    throw error;
  }

  if (response.ok && response.type === "basic") {
    try {
      const cache = await caches.open(RUNTIME_NAME);
      await cache.put(request, response.clone());
    } catch (error) {
      // A cache write failure must never fail a good network response.
    }
  }
  return response;
}

async function fetchWithTimeout(request, timeoutMs) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(request, { signal: controller.signal });
  } finally {
    clearTimeout(timer);
  }
}

async function matchPrecache(request) {
  // Always open our own cache: caches.match() searches every cache on the
  // origin and another app could satisfy the request.
  const cache = await caches.open(PRECACHE_NAME);
  return cache.match(request);
}

async function matchRuntime(request) {
  const cache = await caches.open(RUNTIME_NAME);
  return cache.match(request);
}

/* ---- fan push (F2.4) ---------------------------------------------------- */

const DEFAULT_TITLE = "Liveticker";
const DEFAULT_TAG = "liveticker";
const DEFAULT_ICON = "/static/liveticker/v2/icons/icon-192.png";

function notificationFrom(data) {
  let payload = {};
  try {
    payload = data ? data.json() : {};
  } catch (error) {
    payload = {};
  }
  if (typeof payload !== "object" || payload === null) {
    payload = {};
  }
  return {
    title: payload.title || DEFAULT_TITLE,
    options: {
      body: payload.body || "",
      tag: payload.tag || DEFAULT_TAG,
      icon: payload.icon || DEFAULT_ICON,
      data: { url: payload.url || APP_SCOPE },
    },
  };
}

self.addEventListener("push", (event) => {
  const { title, options } = notificationFrom(event.data);
  event.waitUntil(self.registration.showNotification(title, options));
});

// The push payload is untrusted input: a notification may only open our own
// app, never an arbitrary URL in the notification's name.
function notificationUrl(raw) {
  const fallback = new URL(APP_SCOPE, self.location.origin).href;
  try {
    const url = new URL(raw || APP_SCOPE, self.location.origin);
    if (url.origin !== self.location.origin || !isAppPath(url.pathname)) {
      return fallback;
    }
    return url.href;
  } catch (error) {
    return fallback;
  }
}

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const target = notificationUrl(
    event.notification.data && event.notification.data.url,
  );
  event.waitUntil(
    (async () => {
      const windows = await self.clients.matchAll({
        type: "window",
        includeUncontrolled: true,
      });
      for (const client of windows) {
        if (client.url === target) {
          return client.focus();
        }
      }
      return self.clients.openWindow(target);
    })(),
  );
});

self.addEventListener("pushsubscriptionchange", (event) => {
  // The push service invalidated the subscription. Only the worker can renew
  // it; the page re-syncs teams/preferences on its next visit (it re-upserts
  // the current subscription), so nothing is posted from here -- the worker
  // does not know them and must not overwrite them with an empty list.
  event.waitUntil(
    (async () => {
      try {
        await self.registration.pushManager.subscribe({
          userVisibleOnly: true,
          applicationServerKey: event.oldSubscription
            ? event.oldSubscription.options.applicationServerKey
            : undefined,
        });
      } catch (error) {
        // Offline or unsupported key: the page recovers it later.
      }
    })(),
  );
});

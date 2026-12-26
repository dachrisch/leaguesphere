/*
 * LeagueSphere Scorecard v2 service worker.
 *
 * Served by scorecard_v2.views.ServiceWorkerView from /scorecard/v2/sw.js, so
 * the scope is exactly this app. Django renders the cache version and the
 * precache list into it (see scorecard_v2/views.py — precache_assets() is the
 * single source of truth, tests/test_pwa.py checks every entry resolves and
 * src/swWorker.test.ts executes this file against a fake worker global).
 *
 * Cache policy, on purpose:
 *   - navigations: network first (4 s timeout), then the static app shell so
 *     the SPA can mount from IndexedDB. The Django-rendered page carries a
 *     session-gated CSRF cookie and is never stored.
 *   - /static/scorecard_v2/**: network first, runtime cache fallback, then the
 *     install-time precache. The bundle name is fixed by vite.config.ts, so
 *     cache-first would pin a stale build. The few files of the shared app bar
 *     that live in another app's static directory are precached and answered
 *     the same way, by exact path.
 *   - /media/teammanager/logos/**: network first into the same runtime cache,
 *     trimmed to the newest MEDIA_CACHE_LIMIT responses. A club can replace its
 *     file under the untouched URL, and an offline boot must still show crests
 *     instead of the initials fallback. Every other /media/ path belongs to
 *     another app and is left alone.
 *   - /api/**: never touched. The outbox owns match data, not the worker.
 *   - non-GET: not intercepted.
 *
 * Two caches, because logout must not delete the app's own shell:
 *   - scorecard-v2-precache-<version>: the install snapshot. Survives logout.
 *   - scorecard-v2-runtime-<version>: per-session static responses. Logout
 *     clears it.
 */

const CACHE_PREFIX = "scorecard-v2-";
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
const OFFLINE_EN_URL = "{{ offline_en_url }}";
// Mirrors `Team.logo`'s upload_to in gamedays/models.py. Only this media path is
// cached: /media/ also serves other apps' files, and those are not ours.
const TEAM_LOGO_PREFIX = "/media/teammanager/logos/";
const MEDIA_CACHE_LIMIT = 60;
const NAVIGATION_TIMEOUT_MS = 4000;
const PRECACHE_URLS = {{ precache_urls|safe }};
const PRECACHE_PATHS = new Set(
  PRECACHE_URLS.map((url) => new URL(url, self.location.origin).pathname),
);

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

  // Match data belongs to the outbox (IndexedDB), never to a cache.
  if (url.pathname.startsWith("/api/")) {
    return;
  }

  if (request.mode === "navigate") {
    // Only the app's own pages get the offline shell — another app's page must
    // never be answered with ours.
    if (isAppPath(url.pathname)) {
      event.respondWith(networkFirstNavigation(request));
    }
    return;
  }

  if (
    url.pathname.startsWith(STATIC_PREFIX) ||
    PRECACHE_PATHS.has(url.pathname)
  ) {
    event.respondWith(networkFirstStatic(request));
    return;
  }

  if (url.pathname.startsWith(TEAM_LOGO_PREFIX)) {
    event.respondWith(networkFirstMedia(request));
  }
});

self.addEventListener("message", (event) => {
  const data = event.data;
  if (data === null || typeof data !== "object") {
    return;
  }

  if (data.type === "logout") {
    // Leave nothing of a session behind on a shared device — but keep the
    // precache: the next official must still be able to boot the shell with
    // no network.
    event.waitUntil(clearRuntimeCaches());
    return;
  }

  if (data.type === "skip-waiting") {
    self.skipWaiting();
  }
});

function isAppPath(pathname) {
  // `/scorecard/v2` without the trailing slash is the same page: Django
  // redirects it, and that redirect must not be answered by another app.
  return pathname === APP_SCOPE_BARE || pathname.startsWith(APP_SCOPE);
}

async function networkFirstNavigation(request) {
  try {
    return await fetchWithTimeout(request, NAVIGATION_TIMEOUT_MS);
  } catch (error) {
    // The static app shell is what lets the SPA mount and read IndexedDB.
    const shell = await matchPrecache(APP_SHELL_URL);
    if (shell) {
      return shell;
    }
    // Shell unavailable (its install fetch failed): the explanatory page is
    // better than a browser error.
    const offline = await matchPrecache(offlineUrlFor(request));
    if (offline) {
      return offline;
    }
    return Response.error();
  }
}

/**
 * The offline page in the official's language.
 *
 * Both pages are precached static files, so this only picks one; the German
 * page is the source language and the fallback for everything that does not
 * prefer English. The first Accept-Language tag is the browser's first choice,
 * which is precise enough here (the page has three sentences).
 */
function offlineUrlFor(request) {
  const languages = request.headers.get("accept-language") ?? "";
  return languages.trim().toLowerCase().startsWith("en")
    ? OFFLINE_EN_URL
    : OFFLINE_URL;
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

/**
 * Team logos: network first, runtime-cache fallback.
 *
 * Not cache-first: a club can replace `logo.png` without changing its URL, and
 * the field app must not show last season's crest. The cache is trimmed after
 * every write so a season of logos cannot grow the session cache without bound.
 * Static assets share this cache and are never pruned.
 */
async function networkFirstMedia(request) {
  let response;
  try {
    response = await fetch(request);
  } catch (error) {
    const cached = await matchRuntime(request);
    if (cached) {
      return cached;
    }
    // Nothing stored: the <img> fails and the app shows the initials instead.
    throw error;
  }

  if (response.ok && response.type === "basic") {
    try {
      const cache = await caches.open(RUNTIME_NAME);
      await cache.put(request, response.clone());
      await trimMedia(cache);
    } catch (error) {
      // A cache write failure must never fail a good logo response.
    }
  }
  return response;
}

async function trimMedia(cache) {
  const keys = await cache.keys();
  const logos = keys.filter(
    (key) => new URL(key.url).pathname.startsWith(TEAM_LOGO_PREFIX),
  );
  const stale = logos.slice(0, Math.max(0, logos.length - MEDIA_CACHE_LIMIT));
  await Promise.all(stale.map((key) => cache.delete(key)));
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

async function clearRuntimeCaches() {
  const keys = await caches.keys();
  await Promise.all(
    keys
      .filter((key) => key.startsWith(RUNTIME_PREFIX))
      .map((key) => caches.delete(key)),
  );
}

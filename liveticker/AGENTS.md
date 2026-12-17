# liveticker/ — AGENTS.md

> Module guide. This folder is **hybrid**: a Django app *and* its React app live here together.
> For repo-wide commands, testing setup, and deployment policy see the [root AGENTS.md](../AGENTS.md).

## Purpose
**Real-time game updates** for fans and participants — live scores, statuses, and event logging
(touchdowns, interceptions, etc.), refreshed automatically during active gamedays.

## Role in the system
A read-oriented view over game data owned by [gamedays](../gamedays/AGENTS.md). The React app polls
this app's API for the latest game information. Mobile-first, fan-facing viewing.

---

## Backend (Django)
- `models.py` — fan-push tables (F2): `PushSubscription` (endpoint + keys + switches,
  deliberately no user/IP/UA), `PushSubscriptionTeam` and the transactional
  `PushOutbox` the sender drains. The endpoint/keys are a capability: never logged.
- `service/liveticker_service.py` — assembles the live feed (start here).
- `service/calendar.py` — the ICS subscription feeds: RFC 5545 rendering (escaping,
  folding, Berlin → UTC times, sport-JSON period length) and the published-only
  team/league/gameday scopes with their ETag aggregate.
- `service/result_card.py` — the 1200x630 share image (Pillow): jersey-only
  card projection, deterministic PNG rendering, and the ETag/Last-Modified
  state over game/gameday/result/event/team versions.
- `service/push_outbox.py` / `service/push_payloads.py` — the receiver of
  gamedays' `game_milestone` signal (writes the outbox in the game write's
  transaction) and the send-time notification text.
- `service/push_endpoint.py` — the Web Push endpoint allowlist: subscribe and
  the sender accept only https endpoints on `LIVETICKER_PUSH_ALLOWED_HOSTS`
  (the browser vendors' push services; comma-separated env override), never an
  IP literal or an explicit port. A deployment that routes push through
  another host must add it to that setting.
- `api/` (`views.py`, `serializers.py`, `urls.py`, `push_views.py`) — the polling
  endpoints and the anonymous push config/subscribe/unsubscribe API.
- `urls.py`: `''` serves the legacy page, `v2/` (and `v2/gameday|game/...`)
  serves the v2 ticker, `v2/sw.js` the PWA worker, `v2/result-card/<id>.png`
  the share image, and `calendar/team|league|gameday/<id>.ics`
  the public calendar subscriptions (deliberately outside the `/liveticker/v2/` PWA scope).

---

## Frontend (React + TypeScript, Context/hooks)
- The active ticker is the **v2 app** in `src/v2/` (entry `src/v2/main.tsx`),
  built by `vite.config.v2.mjs` into `static/liveticker/v2/js/`. It replaced the
  legacy JavaScript/Redux app; do not extend the legacy one.
- The legacy app (`src/index.jsx`, Redux under `src/actions/` and
  `src/reducers/`, built by `vite.config.mjs`) still lives in the same folder
  for the old route.
- The v2 app is installable: `static/liveticker/v2/manifest.webmanifest` with
  its icons, `app-shell.html` / `offline.html`, and the Django-rendered worker
  at `/liveticker/v2/sw.js` (`LivetickerV2ServiceWorkerView`). Registration is
  `src/v2/pwa.ts`; the worker never caches `/api/**` (including the SSE
  stream), non-GET requests or the result-card PNGs. It also owns the fan push
  (F2.4): a push shows a notification, a click focuses the tab or opens the
  game link, and an invalidated subscription is renewed. The follow sheet is
  `src/v2/components/FollowTeamButton.tsx` + `NotificationPreferences.tsx`,
  with the Web Push plumbing in `src/v2/push.ts` (no permission prompt without
  an explicit button press).

---

## Conventions & gotchas
- New ticker work is **TypeScript + Context/hooks** under `src/v2/`; only match
  the legacy action/reducer pattern when touching the old app.
- The feed is read-heavy and polled — keep endpoints query-flat and cache-friendly (ETag pattern
  from gamedays applies).
- Live scoring **entry** happens in [scorecard](../scorecard/AGENTS.md); liveticker only displays.

## Tests
```bash
cd leaguesphere && pytest liveticker          # backend (needs LXC test DB)
cd leaguesphere/liveticker && npm run test:run # frontend
cd leaguesphere/liveticker && npm run eslint   # ZERO errors — CI blocks merge
cd leaguesphere/liveticker && npm run build:v2 # builds the v2 bundle the PWA worker precaches
```


## Verify

`npm run verify` runs `test:coverage`, eslint, typecheck/build where declared, and the
Phase 4 diff-scoped frontend branch gate for this app.

## CI scope (scoped CI)

Changes here run: **python-live backend shard (pytest liveticker/tests/) + liveticker_js frontend job (npm --prefix liveticker/).** Scoping details: [Scoped CI](../docs/topics/deployment/scoped-ci.md).

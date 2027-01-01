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
- `service/liveticker_service.py` — assembles the live feed (start here); its team
  envelope carries the additive `display_name` from the team's own `display_name`
  (else `Team.description`), and the additive `formerly` former-name hint (#3266).
  The calendar, result card and push payloads use the same team label. A team
  logo is served only when its file exists (own logo, else the club logo; never
  for an SG), otherwise `null`.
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
- `urls.py`: `''` and the retired `v1/` redirect to `v2/` (302, query kept;
  see [the sunset record](../docs/topics/features/legacy-app-sunset.md)),
  `v2/` (and `v2/gameday|game/...`) serves the v2 ticker, `v2/sw.js` the PWA
  worker, `v2/result-card/<id>.png` the share image, and
  `calendar/team|league|gameday/<id>.ics` the public calendar subscriptions
  (deliberately outside the `/liveticker/v2/` PWA scope).

## Fan app (F1-F6)

The fan-facing ticker stack, served from `/liveticker/v2/` unless noted
(decision D1: the PWA scope never moves):

- **Installable PWA (F1):** manifest, icons, app/offline shell and the worker at
  `/liveticker/v2/sw.js`. The worker never caches `/api/**` (SSE included),
  non-GET or result-card PNGs; push/click/subscription-change handlers live in
  the same worker.
- **Push (F2):** anonymous subscription API under `/api/liveticker/push/`
  (`config`, `subscriptions`, `subscriptions/unsubscribe`; endpoint capability,
  no account), the `PushOutbox` written by the `game_milestone` receiver in the
  game write's transaction, and the `fan-push` sender process. Flags:
  `LIVETICKER_PUSH_ENABLED` (default false) and VAPID public/private/subject from
  the environment (deployment secrets, never committed); `manage.py check`
  fails when enabled without keys. While the flag is off the receivers queue
  nothing and the subscribe/unsubscribe endpoints answer 503 (config still
  answers 200 with `enabled: false`); a queued row older than its window is
  retired by the sender instead of going out late. Infra: `fan-push` in the
  deployed compose files and the agent-stage pair behind
  `ls_agent_stage_push_enabled` (default false).
- **Calendar (F3):** public `.ics` feeds at
  `/liveticker/calendar/{team,league,gameday}/<id>.ics`, outside the PWA
  scope, ETag/304, `STATUS:CANCELLED` for a cancelled gameday. Each event's
  `DESCRIPTION` links the gameday detail page and the liveticker game page.
  The team feed is offered from the public team dashboard, its gamedays list
  and the signed-in home page (`team_calendar_url` hook).
- **Result card (F4):** `/liveticker/v2/result-card/<game_id>.png`,
  jersey-only, ETag/Last-Modified, per-game `og:image` on the game page.
- **Gameday notice (F5):** `GamedayNotice` (OneToOne, kind info/cancel, message
  <= 280, `updated_by`), edited from the gameday staff page under
  `gameday.edit`. It is in the ticker gameday envelope, as a banner on the v2
  pages and in the calendar. A `gameday_notice_changed` signal enqueues one
  notice push per content; a clear cancels pending ones.
- **Player names (F7):** the public feed shows a tick's jersey number alone.
  `LivetickerService._player_name_pairs`/`_apply_player_names` append the last name
  only when the gameday's league season has
  `LeagueSeasonConfig.show_player_names_in_liveticker` (default false, set by
  the league admin in `league-admin`, GDPR). The name comes from the gameday
  roster snapshot (`roster_rows` via the gamedays hook) keyed by
  (team, gameday jersey); an unlisted or ambiguous jersey stays a number. One
  config lookup per response plus one roster query per opted-in gameday. The
  flag is part of the feed ETag, and push, result card and calendar never carry
  player names.

Known gaps and deferred checks:

- The final push only fires from the scorecard `/finalize` path; designer or
  admin result entry sends none.
- Placeholder bracket games are omitted from the calendar until their team is
  assigned. The feed has no placeholder-team flag, so the upcoming follow sheet
  can list a bracket placeholder; the push subscribe endpoint rejects it.
- A notice reaches every follower of the gameday's teams: the three match
  switches do not apply to it in v1.
- No inactive-subscription sweep: the 180-day retention prunes outbox rows
  only. A subscription is deleted only when the push service reports it gone
  (404/410) or after five permanent rejections, so a device that never returns
  can stay in the table longer than that.
- The VAPID key pair must be added to the vault before an environment enables
  push, and the phone push/install checks are deferred until then.

Stage acceptance (not performed yet -- it needs the VAPID keys): open a match
link, install to the home screen, follow a team and opt in, lock the phone,
then check the kickoff/TD/final pushes and their deep link, the calendar
subscription, the result card/OG preview, and a staff notice with its banner
and push; inspect tables, payloads and logs for PII.

---

## Frontend (React + TypeScript, Context/hooks)
- The ticker is the **v2 app** in `src/v2/` (entry `src/v2/main.tsx`),
  built by `vite.config.v2.mjs` into `static/liveticker/v2/js/` (`npm run
  build`). The legacy JavaScript/Redux app and its `vite.config.mjs` have been
  removed.
- Shared i18n config and catalogs live in `src/i18n/` (used by v2).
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
- **Action placement (issue #3331):** game-scoped actions sit in the score
  card's `actions` slot (icon-only bell followed by `ShareMenu`), while
  gameday-scoped actions sit in `TopBar` (date/venue/game count, the schedule
  link and one `CalendarButton`). `ActionMenu.tsx` is the shared disclosure
  popover; share and clipboard logic lives in `share.ts` / `clipboard.ts`. The
  header's `ShareButton` renders only when no game detail is open.
- **Following upcoming games (issue #3333):** `NoLive` mounts the same
  `FollowTeamButton` at the top right of the "Nächstes Spiel" panel for the two
  teams of the game it shows; there is no bell when no upcoming game exists or
  the gameday is cancelled. `GamedaySection` treats a URL that names a
  `Geplant` game as that panel's game (even while other games are live, with
  the live strip still visible to switch), keeps it out of the Next list, and
  shows its normal `GameDetail` once it goes live. The header share button
  follows the same game as the panel.

---

## Conventions & gotchas
- New ticker work is **TypeScript + Context/hooks** under `src/v2/`; the
  legacy action/reducer app and its `vite.config.mjs` have been removed.
- The feed is read-heavy and polled — keep endpoints query-flat and cache-friendly (ETag pattern
  from gamedays applies).
- Live scoring **entry** happens in [scorecard](../scorecard/AGENTS.md); liveticker only displays.

## Tests
```bash
cd leaguesphere && pytest liveticker          # backend (needs LXC test DB)
cd leaguesphere/liveticker && npm run test:run # frontend
cd leaguesphere/liveticker && npm run eslint   # ZERO errors — CI blocks merge
cd leaguesphere/liveticker && npm run build # builds the v2 bundle the PWA worker precaches
```


## Verify

`npm run verify` runs `test:coverage`, eslint, typecheck/build where declared, and the
Phase 4 diff-scoped frontend branch gate for this app.

## CI scope (scoped CI)

Changes here run: **python-live backend shard (pytest liveticker/tests/) + liveticker_js frontend job (npm --prefix liveticker/).** Scoping details: [Scoped CI](../docs/topics/deployment/scoped-ci.md).

## i18n

- Frontend copy lives in `src/i18n/locales/{de,en}/<namespace>.json` (ls-i18n). German is
  the source language and the fallback; keep English filled and run
  `npm run i18n:check` (also part of `npm run verify`).
- Components read `t("ui:…")` from `useTranslation()`; tests keep the German default and
  an English test switches the language explicitly.
- Backend copy uses Django gettext with semantic keys in
  `locale/<language>/LC_MESSAGES/django.po`; update it with
  `python3 scripts/update_i18n_catalogs.py --app <app>`, never with `makemessages` by hand.
- Conventions: [ADR 0032](../docs/topics/architecture/adr/0032-i18n-strategy.md) and
  [ADR 0033](../docs/topics/architecture/adr/0033-i18n-catalog-keys.md).

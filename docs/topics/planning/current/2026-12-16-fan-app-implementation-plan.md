# Fan App — User & Feature Plan (Weeks 1–4)

> **Status:** AGREED with sparring 2026-12-16; proposed for Chris review; tracked in the Fan app GitHub epic #3103 and task sub-issues #3105–#3124 (coordination #3104).
> **Scope:** item 1 of the agreed counter-minimum (`2026-12-15` accord). Trust pack (week 5) and governance (week 6) are separate plans.
> **Source of truth:** liveticker v2 is the sole implementation source. The old liveticker has been replaced; this plan targets `liveticker/src/v2`, `liveticker/templates/liveticker/v2.html` and the v2 URL space.

**Goal:** a Verband can share one match link on a phone. A fan gets a home-screen app, follows a team, receives lock-screen updates for kickoff, touchdowns and final score (and cancellation notices), taps straight into the live game, subscribes to the team/league calendar, and shares a result card — without an account, a native app, or a new background platform.

---

## 1. What the user gains

| Who | Today | After this plan |
|---|---|---|
| **Fan / parent** (no account) | Opens a mobile web page; live scores only while the tab is open; no install, follow, notification, calendar or social card. | Opens one match link → installs the ticker to the home screen → follows a team → locks the phone and receives kickoff / touchdown / final alerts → taps the alert into the live match → subscribes to a team or league calendar → shares a jersey-only result card. |
| **League official / communications** | Cancellations have no single public notice on the ticker; followers cannot be reached on the phone. | Publishes a gameday cancellation/notice once: it appears as a banner on the public gameday/match pages and is pushed to fans following the teams in that gameday. |
| **Parent concerned about minors' data** | Public pages avoid names, but nothing tells a fan that push follows only team preferences. | Push subscriptions store **team preferences + Web Push endpoint/keys only** — no names, pass numbers, player IDs, IP or user-agent; push payloads contain team short names, score, event kind and a deep link only. |
| **Association decision maker** | “Open source, but the fan experience stops at the browser tab.” | A complete fan loop that matches Ticker's visible phone story without a native app, app-store gate, or closed platform — built on the live SSE stream and open export. |

**Six moments that define success**
1. A fan installs the ticker from a shared match link and opens it standalone.
2. A fan follows a team and opts into alerts; the browser permission is requested only after that explicit action.
3. With the phone locked, the fan gets a kickoff, touchdown and final notification; tapping one opens the exact game.
4. The fan adds the team or league calendar to the phone's calendar app; reschedules update the same event UID.
5. The fan shares a result card image; link previews show the same jersey-only card.
6. Staff publish a gameday cancellation notice; the public page shows a banner and followers receive a push. Athletic data stays free of player names/IDs.

---

## 2. Features and their user flows

Each feature below is described first by **what the user gains**, then split into implementation parts with exact targets and verification.

### F1 — Installable ticker (home-screen fan app)

**What the user gains:** one tap from the match link to an app icon; opens standalone with a live feel and a clear offline fallback instead of a browser error; updates arrive on the next visit without reinstalling.

**User journey:** open `/liveticker/v2/...` → install prompt (Android/Chrome) or “Share → Add to Home Screen” guidance (iOS) → icon launches standalone → the existing SSE match page works unchanged → after a deploy, the app reloads once into the fresh bundle.

**Acceptance:** Android/Chrome shows the install prompt from a match page; iOS home-screen launch runs standalone; offline navigation shows the ticker offline shell; live API/SSE is never served from cache; old install cache is replaced after deploy.

**Implementation parts**

| Part | Build | Primary files | Verify / estimate |
|---|---|---|---|
| **F1.1 Manifest & app identity** | `manifest.webmanifest` (`start_url=/liveticker/v2/`, `scope=/liveticker/v2/`, `display=standalone`, `lang=de`, palette), 192/512/maskable icons, template manifest/theme-color/apple-touch-icon links. | `liveticker/static/liveticker/v2/manifest.webmanifest`, `.../icons/*`, `liveticker/templates/liveticker/v2.html` | Manifest fields/icons resolve; nginx already serves `.webmanifest` as `application/manifest+json`; ~0.5 d |
| **F1.2 Service worker + offline shell** | Django-rendered worker at `/liveticker/v2/sw.js` copying `scorecard_v2.views.ServiceWorkerView` (precache build discovery, cache version stamp, anonymous/no-CSRF); static offline shell; navigation network-first → shell; static cache fallback; `/api/**`, `/api/liveticker/stream/**`, non-GET and **`/liveticker/v2/result-card/*.png`** never cached. | `liveticker/views.py` (`LivetickerV2ServiceWorkerView`), `liveticker/urls.py` (`v2/sw.js`), `liveticker/static/liveticker/v2/sw.js`, `offline.html`/`app-shell.html` | `liveticker/tests/test_pwa.py`: precache/route/exclusion; missing worker raises `ImproperlyConfigured`; ~1 d |
| **F1.3 Registration & update handoff** | Register only on `/liveticker/v2/` paths; skip Vite dev port; reload once on `controllerchange` (adapt `scorecard_v2/src/serviceWorker.ts`). | `liveticker/src/v2/pwa.ts`, `liveticker/src/v2/main.tsx` | Vitest registration/update tests; install/update on a real phone; ~0.5 d |
| **F1.4 Worker tests & template cleanup** | Port fake-worker execution tests; verify card-PNG exclusion, stream/API exclusion; update stale `LivetickerV2View` docstring/`liveticker/AGENTS.md` notes during docs gate. | `liveticker/src/v2/__tests__/pwa.test.ts`, `liveticker/static/liveticker/v2/sw.js` tests | Worker fetch-handler test suite; ~0.5 d |

**Estimate F1:** ~2.5 dev-days. **Depends on:** URL-scope decision below (Part F0 if clean `/liveticker/` URL chosen).

### F2 — Follow a team and receive match alerts (Web Push)

**What the user gains:** the reason to come back. A fan follows a team without creating an account, chooses which moments matter (kickoff, touchdown, final), and gets them on the lock screen even when the tab is closed. Tapping a notification lands on the live game. Unsubscribing removes the push subscription and preferences.

**User journey:** tap the bell on a game/team → explicit “Benachrichtigungen erlauben” action → browser permission → subscription stored with team + three toggles → phone locked → staff/capture records kickoff/TD/final → notification arrives → tap opens `/liveticker/v2/gameday/<g>/game/<id>/` → sheet lets the fan toggle prefs or unsubscribe. iOS users opening a browser tab see guidance to install to the home screen first.

**Acceptance:** subscription API accepts only valid https push endpoints + key material + non-placeholder team IDs; row contains no personal data; prefs round-trip; one notification per real event; replay/rebuild sends nothing; undone/deleted TD sends nothing; dead endpoint (404/410) removed; toggles/unsubscribe reflected in the next send; work appears on a real Android Chrome and installed iPhone iOS 16.4+ on stage. **Known gap documented:** final push fires only through scorecard `/finalize` (`game_device_views.py:115`); a result saved in the designer results editor or admin sets no milestone and sends no final push in v1.

**Implementation parts**

| Part | Build | Primary files | Verify / estimate |
|---|---|---|---|
| **F2.1 Fan subscription model & anonymous API** | Models `PushSubscription` (endpoint unique, p256dh, auth, 3 bool prefs, timestamps — **no user/IP/UA**), `PushSubscriptionTeam` (subscription+team unique, team FK), `PushOutbox` (dedupe_key unique, kind, game/gameday FKs, ref, optional notice payload, status, attempts, available_at, locked_at, sent_at, last_error); create `liveticker/migrations/__init__.py` + `0001_initial.py` (no migrations folder exists yet). API: `GET /api/liveticker/push/config/`, `POST /api/liveticker/push/subscriptions/`, `POST /api/liveticker/push/subscriptions/unsubscribe/`; `authentication_classes=[]`; **scoped** throttle with `NUM_PROXIES` check (not global per-IP AnonRateThrottle); validate https/key lengths, max 50 teams, reject placeholder teams; never log endpoint/keys. Extend liveticker team envelope with stable `id`; regenerate OpenAPI + ls-client types. | `liveticker/models.py`, `liveticker/migrations/__init__.py`, `liveticker/migrations/0001_initial.py`, `liveticker/api/push_views.py`, serializers, `liveticker/api/urls.py`, `league_manager/settings/base.py`, `liveticker/api/serializers.py` | API/model tests: validation, idempotent upsert, no PII columns, throttle scope, query counts; ~2–2.5 d |
| **F2.2 Match milestone triggers & outbox enqueue** | `gamedays/signals.py`: `game_milestone(kind, game_id, ref)` sent inside caller's transaction. Fire at the **gamedays service seam**: kickoff in `GameService.update_gamestart`, final in `update_game_finished`, touchdown inside the atomic block of `GameService._write_gamelog` **after `write()` and only for TD rows newly inserted by this write** (`isDeleted=False`, sequence not present before the write). **Transaction decision (in ticket):** add an explicit `with transaction.atomic():` inside `GameService.update_gamestart` and `update_game_finished` around the state/marker write + signal emission — do not rely on `audited_game_write`, which opens a transaction only when write audit applies. `_write_gamelog` already runs `write()` inside its `transaction.atomic()`; emit the signal there. `_write_gamelog` also runs delete paths and can return an earlier result via claim on repeated `client_id` — emit **nothing** on delete or claim-hit returns. Identify TD via `gameevents` vocabulary constants, never event-name string literals (`check_event_literals`). **No projection/`append_submission` hook.** Dedupe: `game:<id>:kickoff`, `game:<id>:final`, `game:<id>:td:<teamlog sequence>`. `liveticker` receiver connected in `apps.ready` writes `PushOutbox` in the same transaction. Marker refs carry no info (`_create_log_entry` uses `get_or_create` at seq 0) — row-exists check is **TD-only**. TD row `available_at = now + 45 s`. Replay/rebuild do not pass through these seams. Payloads rendered at send time. | `gamedays/signals.py`, `gamedays/service/game_service.py` sends, `liveticker/apps.py`, `liveticker/service/push_outbox.py`, `liveticker/service/push_payloads.py` | Signal/gamedays tests + `test_push_triggers.py`: v1 & v2 TD each one row, kickoff/final once, replay zero, v1 delete → 0 rows, v2 undo → 0 rows, repeated `client_id` → 0 rows, query counts; ~2 d |
| **F2.3 Follow / preferences UI & permission flow** | Bell button on game/gameday context; follow sheet listing teams + Anstoß/Touchdown/Endstand toggles; remove/unsubscribe. Fetch config; subscribe only after explicit user action; permission denied/unsupported/iOS-not-installed guidance; local prefs sync; i18n keys and accessible labels. | `liveticker/src/v2/components/FollowTeamButton.tsx`, `NotificationPreferences.tsx`, `liveticker/src/v2/push.ts` (or hook), `styles.css` | Vitest for permission states, API calls, prefs sync; branch coverage; ~2.5 d |
| **F2.4 Service-worker push & click handlers** | In the v2 worker: `push` → `showNotification` (title/body/tag/url/icon); `notificationclick` → focus existing client or open deep link; `pushsubscriptionchange` re-subscribe/resync where supported. Keep within `/liveticker/v2/` scope; no API/stream/card caching. | `liveticker/static/liveticker/v2/sw.js`, worker tests | Worker JS test cases for parse/tag/open/focus; ~1 d |
| **F2.5 Outbox worker + in-repo infra slice** | `fan-push` worker command + sender service: claims pending rows; **before sending a TD, checks `TeamLog.objects.filter(gameinfo=game, sequence=ref, isDeleted=False)` together with the matching TD event from the vocabulary exists; otherwise skips** (undo only flips `isDeleted=True`; it does not delete the row); resolves followers at send time (placeholder teams resolve once assigned); renders title/body from current score at send time; sends pywebpush/VAPID with timeout; marks sent; 429/5xx retry/backoff (max 5 → dead); 404/410 deletes subscription + prefs; no endpoint/key logs; `--once` and status/metrics; fail fast if enabled without keys. **Infra:** pin `pywebpush` in `pyproject.toml` + `uv.lock`; add `fan-push` service to `deployed/docker-compose.yaml`, `.staging.yaml`, `.demo.yaml` and `container/ansible/roles/ls_agent_stage/templates/docker-compose.agent-stage.yaml.j2`; add VAPID vars to `container/ansible/roles/ls_app/templates/ls.env.j2` via vault. Own reviewed slice; test on agent stage before prod. **Not** the SSE broadcaster or web process. | `liveticker/service/push_sender.py`, `liveticker/management/commands/run_fan_push_worker.py`, compose/ansible templates, tests | Mocked webpush tests: disabled/no send, batching/lock, backoff, dead-sub cleanup, **undo → skip, undo-then-redo before `available_at` → exactly one push**, TD delay, score at send, missing-key failure; ~2.5–3 d |

**Estimate F2:** ~10–11 dev-days. **Dependencies:** F2.2 & F2.5 need F2.1; F2.3/F2.4 need F2.1 + F1.2; F2.5 is the long critical path (F2.1 → F2.2/F2.5 → device test).

### F3 — One-tap calendar subscription

**What the user gains:** the team's or league's fixtures appear in the phone calendar and stay updated without checking the website; reschedules keep the same calendar entry; once the notice feature (F5) is live, cancellations show as cancelled.

**User journey:** open game/team/gameday page → tap “Kalender abonnieren” / copy subscription link → phone subscribes to the `.ics` feed → events show with team short names, time, venue and link back to the ticker.

**Acceptance (week 1, without cancellations):** valid RFC 5545 feed; only published gamedays; team feed scoped to its games and league feed to the league; draft games absent; stable UID across reschedules; ETag gives 304; empty feed is valid; unassigned placeholder games are visibly documented as a gap (not shown until real teams exist). Cancelled status and notice-version ETag arrive with F5.2, not F3.

**Implementation parts**

| Part | Build | Primary files | Verify / estimate |
|---|---|---|---|
| **F3.1 ICS generator** | Pure-Python service: PRODID/CALNAME/TIMEZONE; one VEVENT per game, stable `UID:ls-gameday-<gameday_id>-game-<game_id>@leaguesphere`; UTC DTSTART/DTEND from Europe/Berlin; DTEND derived from sport JSON `periods` (~60-min fallback), exclusive end; SUMMARY short team names; LOCATION address; DESCRIPTION deep link; line folding/escaping; reject placeholder/unassigned games. (`STATUS:CANCELLED` comes in F5.2.) | `liveticker/service/calendar.py` | Unit tests DST, exclusive end, stable UID, escaping, placeholders; ~0.5–1 d |
| **F3.2 Public routes + conditional cache** | Public team and league `.ics` routes under `/liveticker/calendar/...` (outside SW scope); published-only query using existing public query layer; ETag keyed on max gameday/game version + count (notice version added in F5.2); `If-None-Match` → 304; `text/calendar; charset=utf-8`; caching; 404 unknown ids. | `liveticker/urls.py`, view in `liveticker/views.py`, `liveticker/service/calendar.py`, tests | `liveticker/tests/test_calendar.py`: draft hidden, scoping, 304, query counts, empty feed; ~0.5 d |
| **F3.3 Calendar action UI** | “Kalender abonnieren” / copy link on game/team/gameday context; absolute URL built from request; hints for adding to phone calendar. | `liveticker/src/v2/components/CalendarButton.tsx`, tests | Vitest link/copy states; ~0.5 d |

**Estimate F3:** ~1.5–2 dev-days. **Independent of push and notices in week 1**; can run in parallel.

### F4 — Share a live result card (jersey-only image + link preview)

**What the user gains:** one tap produces a visual card for the match — readable in a club chat or social feed and rendered as the link preview when the game URL is shared. No player names or pass numbers appear; only team short names, score, status and match context.

**User journey:** open a game page → tap “Ergebnis-Karte teilen” → native share sheet receives the PNG when supported, otherwise the image opens/copies → friends see a dark-themed card with BBS 20:14 VAN and live/final state; sharing the page URL shows the same image as `og:image`.

**Acceptance:** 1200×630 PNG; draft/nonexistent game 404; updates when score/status changes; ETag/Last-Modified 304; card contains no player names; per-game og:image and og:url on the game page; share action works on phone; result card path excluded from SW cache.

**Implementation parts**

| Part | Build | Primary files | Verify / estimate |
|---|---|---|---|
| **F4.1 Result card renderer** | Pillow service producing deterministic 1200×630 PNG from team short names, score or pre-start placeholder, status (`LIVE`/final/kickoff), gameday/date/league; no names/pass numbers; deliberate typography/colors with bundled/licensed fonts; 404 for drafts. | `liveticker/service/result_card.py` | Pillow tests dimensions/PNG/status/unknown score/no names; ~1 d |
| **F4.2 Card endpoint + cache contract** | Public `/liveticker/v2/result-card/<game_id>.png` view; ETag + Last-Modified keyed on game/result/last-event version; `Cache-Control`; content type; query count; draft hiding consistent with ticker serializer. | `liveticker/views.py`, `liveticker/urls.py`, tests `test_result_card.py` | 200/304/draft 404/query-count/header tests; ~0.5 d |
| **F4.3 OG metadata + share action** | Per-game `{% block og_image %}` / `{% block og_url %}` overrides + a new optional `{% block og_image_meta %}` in `base.html` for width/height meta (base currently has the og_image block but no dimensions meta); absolute card URL; `ResultCardButton` using Web Share API with image when canShare, else open/download/copy URL. | `league_manager/templates/base.html`, `liveticker/templates/liveticker/v2.html`, `liveticker/src/v2/components/ResultCardButton.tsx` | Template/OG tests + Vitest share branch tests; ~0.5–1 d |

**Estimate F4:** ~2 dev-days. **Independent**; can run week 1–2 in parallel after F1 template links.

### F5 — Public gameday notice / cancellation banner (with push)

**What the user gains:** if a gameday is cancelled or has an important notice, anyone opening the ticker sees it immediately — no hunt through chat groups — and followers of affected teams get the push on their phone. Club/league staff publish it once from the existing gameday administration.

**User journey:** staff opens gameday edit → marks cancellation or writes a short notice → public v2 gameday/game page shows banner → followers of teams in that gameday get a push pointing at the gameday → staff clears notice: banner disappears; no retraction push in v1.

**Acceptance:** only authorised staff can edit; notice update bumps `Gameday.updated_at`; public payload/banner reflects active notice; one push per notice content; clearing sends none; placeholder teams resolve at send; draft gamedays stay hidden.

**Implementation parts**

| Part | Build | Primary files | Verify / estimate |
|---|---|---|---|
| **F5.1 Notice model + staff control + freshness** | `GamedayNotice` (OneToOne gameday; kind info/cancel; message ≤280; updated_by; updated_at) in `gamedays/models.py`; minimal edit control on existing gameday staff surface with existing gameday-edit permission; save/clear must bump `Gameday.updated_at` on every `update_fields` path; ETag freshness test like `test_gameday_list_etag_freshness.py`. | `gamedays/models.py`, serializer/view/form, tests | Model/permission/freshness tests; ~1 d |
| **F5.2 Public notice in payload + banner UI + ICS cancellation** | Expose active notice in public gameday/liveticker payload; generate types; `GamedayNoticeBanner` in v2 at top of gameday/game views, German copy, accessible, cancellation styling. **ICS sub-item:** map active cancellation to `STATUS:CANCELLED` in `liveticker/service/calendar.py` and add notice version to the ICS ETag; F5 tests cover cancelled feed + ETag invalidation on notice change. | `gamedays/api/...`, `liveticker/service/calendar.py`, `liveticker/src/v2/components/GamedayNoticeBanner.tsx`, generated types | API/template + Vitest banner states + `test_calendar.py` cancellation/ETag; ~1–1.5 d |
| **F5.3 Notice signal + push enqueue** | `gamedays/signals.py::gameday_notice_changed` on save/clear; `liveticker` receiver enqueues `kind=notice`, `dedupe_key=notice:<gameday_id>:<sha>` (only on active notice; clear no push v1), payload carries notice message/kind; recipients are followers of resolved gameday teams. | `gamedays/notice` service/signals, `liveticker/service/push_outbox.py`, tests | Save once/clear no push/placeholder-resolve tests; ~0.5 d |

**Estimate F5:** ~2–2.5 dev-days. **Depends on:** F2.1 models + F2.5 worker for delivery; F5.2 on generated types.

### Explicitly not in this plan

Weather, gameday PDF, public stats pages, **names/player IDs in push subscriptions or payloads**, native app, anonymous privacy self-service submission, broadcast with delivery tracking, self-serve tenant. Trust pack and governance are weeks 5–6. No changes to Scorecard v2's PWA or other apps.

---

## 3. Implementation order, estimates and delivery gates

**URL-scope decision before F1 (for Chris):** `/liveticker/v2/` is currently live and all deployed configs point to it. Keep it permanently and installs never break; or move v2 onto `/liveticker/` **before** F1 (a ~1-day F0 lane: v2 owns `/liveticker/`, `/v2/...` 301s, flag branch retired, old view removed). A later move would silently drop every installed web-push subscription, so this is decided first. The plan uses `/liveticker/v2/` paths below; if “clean URL” is chosen, substitute `/liveticker/` everywhere and add F0 in week 1 before F1.

| Week | Feature parts in flight | End-of-week user-visible gate |
|---|---|---|
| **1 (days 1–5)** | F0 if chosen → F1.1–F1.4; F3.1–F3.3; F4.1–F4.3 | On stage: a phone installs from a match link; team/league `.ics` returns 304 (cancelled status deferred to F5); result PNG and `og:image` preview work |
| **2 (days 6–10)** | F2.1 → F2.2/F2.5 start; F2.3 skeleton; F2.4 worker push handlers; F5.1–F5.3 start | On stage: subscribing returns prefs; kickoff/TD/final create outbox rows; notice banner renders |
| **3 (days 11–15)** | F2.5 worker + infra enables real sends; F2.3 finish; F5.3 notice push; F3/F4 polish | On stage: real push arrives on Android and installed iPhone; dead subscription cleanup works; SSE unaffected |
| **4 (days 16–20)** | F2.3 accessibility/i18n polish; schema/generated contract + all gates; docs; manual device test; buffer | Acceptance demo + butterfly review + sparring/queen scope check + stage sign-off before any production ask |

**Effort:** F1 2.5 d + F2 10–11 d + F3 1.5–2 d + F4 2 d + F5 2–2.5 d + contracts/docs/gates ~2–3 d ≈ **20.5–23 dev-days** (+ ~1–2 d buffer under the 24-day ceiling) across 3 parallel lanes in 20 days. Critical path: F2.1 → F2.2/F2.5 → device test ≈ 13 days. F0 adds ~1 day inside week 1 if selected.

**Lanes/dependencies:** Lane A F1/F4 shell+card; Lane B F2 models/triggers/worker/infra; Lane C F3 calendar + F5 notice + UI/contracts. Landing sequence for migrations: F2.1 `liveticker/migrations/__init__.py` + `0001_initial.py` and F5.1 gamedays migration may land in any order; never run two gamedays migrations in parallel with RBAC/i18n lanes. Every part lands behind `LIVETICKER_PUSH_ENABLED=false` for push, with no dead PWA/ICS/card paths.

---

## 4. Cross-cutting technical contract (reference for implementers)

### Architecture
```
gamedays service seam (signals in caller's transaction)
  GameService.update_gamestart        → game_milestone("kickoff", game_id, ref)
  GameService._write_gamelog          → game_milestone("touchdown", game_id, teamlog_seq)
                                          only for newly inserted TD rows (never deletes/claim-hits)
  update_game_finished                → game_milestone("final", game_id, ref)  [inside transaction.atomic]
  GamedayNotice save/clear            → gameday_notice_changed(gameday_id, ref)
        │  gamedays/gameevents never import liveticker
        ▼
  liveticker receiver (connected in apps.ready) → PushOutbox (dedupe_key unique, same txn)
        ▼
  fan-push worker (separate compose service): claims rows; checks TD TeamLog(sequence=ref, isDeleted=False) + TD event exists;
  resolves followers incl. placeholder teams at send time; renders title/body from current score;
  pywebpush/VAPID send; 404/410 delete subscription; 429/5xx backoff
        ▼
  liveticker/v2/sw.js push → notificationclick → /liveticker/v2/gameday/<g>/game/<id>/
```
**Models:** `PushSubscription` (UUID, endpoint unique, p256dh, auth, `notify_*` bools, timestamps; no user/IP/UA), `PushSubscriptionTeam` (subscription+team unique; team FK CASCADE), `PushOutbox` (dedupe_key, kind, game, gameday, ref, optional notice payload, status, attempts, available_at, locked_at, sent_at, last_error), `GamedayNotice` (in `gamedays`, set above). No player/person FK. `GamedayNotice` save/clear bumps `Gameday.updated_at`.

### Public contract summary
- `GET /api/liveticker/push/config/` → `{enabled, vapid_public_key}`; flag off returns disabled/404-safe.
- `POST /api/liveticker/push/subscriptions/` — upsert by endpoint; `{endpoint, keys:{p256dh,auth}, teams:[ids], prefs:{kickoff,touchdown,final}}`; validation/throttle above; returns `{id, teams, prefs}`.
- `POST /api/liveticker/push/subscriptions/unsubscribe/` — `{endpoint}` capability; idempotent.
- `GET /liveticker/calendar/team/<id>.ics`, `GET /liveticker/calendar/league/<id>.ics` (UTC/Europe-Berlin conversion, ETag/304).
- `GET /liveticker/v2/result-card/<game_id>.png` (1200×630 PNG, ETag/Last-Modified).
- Liveticker game payload team envelope gains stable `id`; notice added to public gameday/liveticker payload.

### PWA / SW specifics
- Scope fixed to `/liveticker/v2/` (or `/liveticker/` if F0 chosen); legacy paths never controlled.
- SW precaches offline static shell + assets from `liveticker/static/liveticker/v2/js`, version stamped; network-first navigation and static; **never** `/api/**`, `/api/liveticker/stream/**`, non-GET, or `/liveticker/v2/result-card/*.png`; `skipWaiting`/`clients.claim`; reload once on update.
- `/liveticker/v2/sw.js` anonymous, no CSRF, `Cache-Control: no-cache`, JS content type, `ImproperlyConfigured` if source missing.
- Calendar URL is outside SW scope intentionally.

### Trigger/undo rules
- Only gamedays signal seams; never `gameevents` projector/rebuild/replay or `append_submission`.
- `_write_gamelog` is not a pure insert path: it also runs `delete_gamelog` / `delete_gamelog_entry` and may return an earlier result through `claim` on repeated `client_id`. Emit `game_milestone("touchdown", ...)` only after `write()` inside the atomic block, for TD rows **newly inserted** by this write (`isDeleted=False`, sequence absent before the write); never on delete or claim-hit paths. Identify TD through `gameevents` vocabulary, not literal names.
- Key TD dedupe on TeamLog sequence; kickoff/final keys separate; marker ref is informational only. TD rows wait 45 s. **Undo only sets `isDeleted=True`; it does not delete the TeamLog row.** Before sending a TD, the worker checks `TeamLog(gameinfo=game, sequence=ref, isDeleted=False)` together with the TD event from the vocabulary exists; otherwise it skips. Undo-then-redo before `available_at` sends exactly one push. No correction/undo push rows; no retraction push for an already-sent TD (v1 limitation).
- A v2 TD undo test goes `undo.py` + `append_submission` then asserts the worker skips; a redo before send sends exactly one.
- Replay/rebuild tests prove zero outbox rows; query count flat on append path.
- **Known gaps documented:** final push fires only via scorecard `/finalize` (`game_device_views.py:115`) — designer result editor/admin entry produces no final push; placeholder teams are rejected by follow API and resolved at send time; team ICS omits unassigned placeholder games until assigned.

### Privacy, security, operations
- Subscriptions/payloads/logs contain no names, player IDs, pass numbers, IP, UA; endpoints/keys treated as secrets and redacted from logs. Max 50 teams; reject placeholders; scoped throttle + `NUM_PROXIES`; `authentication_classes=[]`.
- Flags: `LIVETICKER_PUSH_ENABLED=false` default; missing VAPID keys fail fast; separate stage/prod keys in vault; rotation invalidates subscriptions (re-subscribe).
- Infra in-repo: `pywebpush` + `uv.lock`, compose service definitions + agent-stage template + `ls.env.j2`; own reviewed slice, agent-stage tested before prod. No Celery/Redis; fan-push separate from web and single-process SSE worker.
- Data lifecycle: cascade team prefs on subscription/team delete; worker deletes dead 404/410 subscriptions; prune old outbox rows; 180-day inactive cleanup.

### Repo gates and deliverables
- All repo gates from AGENTS.md: black, eslint zero errors, tsc, vitest coverage, changed-branch coverage 100%, DB query assertions on changed DB tests, source-size/complexity budgets, event-literal vocabulary gate, OpenAPI schema + generated ls-client types/vocabulary, app-boundary/import-linter, props budget where applicable.
- Update stale `LivetickerV2View` docstring and `liveticker/AGENTS.md`; add planning doc links; in-app help topic for fan install/follow/alerts/calendar/card if user-facing.
- Required tests by area: `liveticker/tests/test_pwa.py`, `test_calendar.py`, `test_result_card.py`, `liveticker/tests/api/test_push_api.py`, `liveticker/tests/test_push_triggers.py`, `test_push_worker.py`, gameday notice/ETag freshness tests, gamedays signal tests, frontend Vitest suites + worker JS tests.

### Risks and decisions
1. **URL permanence (Chris decision before F1):** keep `/liveticker/v2/` vs F0 move to `/liveticker/` first; later move silently drops push subscriptions.
2. **Trigger correctness:** service seam methods must be confirmed exactly on master; v2 no longer emits period_start/period_end events; tests must cover v1 and v2 Teams; no `append_submission` hook.
3. **iOS Web Push:** iOS 16.4+, installed home-screen app, explicit gesture; real iPhone stage test required (manual).
4. **Shared-file ownership:** `gamedays/models.py`, `gamedays/service/game_service.py`, `gamedays/signals.py` and serializer/schema files overlap RBAC/i18n lanes; check active lanes; keep changes minimal/append-only.
5. **Placeholder teams:** follow API rejects; sends resolve at send time; team ICS doesn't show unassigned playoff games (documented gap).
6. **At-least-once delivery:** duplicates possible after crash/retry; notification `tag` dedupes on device; no per-subscription delivery ledger v1.
7. **German payloads v1:** titles/bodies rendered backend German (gettext); fan-language selection is future work.

### Definition of done
All six user moments demonstrated on stage; all F1–F5 parts accepted with tests and gates; privacy log inspection shows no player/person data in subscriptions/payloads/logs; real Android Chrome and installed iOS 16.4+ push verified on stage; calendar/card/notice validated; docs/AGENTS/help updated; butterfly reviews diffs; sparring/queen confirm scope match; Chris reviews acceptance evidence before any production decision.

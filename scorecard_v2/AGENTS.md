# scorecard_v2 — Agent Guide

React/TypeScript field-entry app. Run `npm ci`, then `npm run test:run`,
`npm run eslint` and `npm run build` from this directory.

The games list shows the additive `home_display`/`away_display` fan labels
when the server sends them (falling back to the full `Team.description` in
`home`/`away`, which stays the setup/log matching value, #3267); team logos
are also keyed by the directory `fan_name`.

## Header

- `src/components/AppHeader.tsx` renders the site's app bar (ADR 0034) with the
  shared `ls-*` classes of `league_manager/css/site_header.css`, linked in both
  HTML shells before the app's CSS. Do not copy its rules into `app.css`; only
  overrides live there ("app bar"). `tests/test_shared_app_bar.py` pins the
  shared classes and menu variables.
- `src/app/siteNavigation.tsx` loads the "Alle Bereiche" sections and access links
  (`/api/nav/catalogue/`) and the live state (`/liveticker/status/`) once per tab.
  Neither may ever block or fail a screen.
- `AllAreas.tsx` is the menu: a panel from `1200px`, a full-screen sheet below.
  Tracking passes `inGame`, which removes it.
- The header spans the window; `.app-shell` is centred below it in `.app-frame`.
  From `600px` title and back sit in the `.appbar-context` toolbar under the bar.
  Below `600px` (focus mode) the bar itself shows back (or the menu, where there
  is no way back) and the two-line title.
- `AccountMenu` shows username, email, Mein Bereich and the access links, and
  keeps the theme choice, language, legal links and **Abmelden**. Every logout
  goes through `session/logout.ts`, never through the site's form.
- The bar is navy in every theme. Its menus follow the theme through the
  `--ls-menu-*` variables mapped in `app.css`.
- The stylesheet and logos belong to `league_manager`; they work offline because
  `PRECACHE_ASSETS` in `views.py` lists them.

## Wide layouts

- Below `900px`, Tracking keeps the original single-column layout; GameList
  keeps it below `1040px` (`WIDE_LIST_QUERY`).
- At `900px`, Tracking uses a two-pane log/controls grid capped by
  `--shell-width-track` (`1100px`). At `1040px` GameList uses its
  sidebar/timetable layout capped by `--shell-width-wide` (`1376px`): the 380px
  sidebar plus a two-field plan (568px) need that width. A one-field day keeps
  the plain list. The plan's time column is sticky when more fields scroll.
- Height is a breakpoint too. A phone on its side (`min-width: 640px`,
  `max-height: 520px`, landscape) gets the two-pane Tracking grid: board,
  possession and log on the left, every control plus the saved strip on the
  right. A short upright phone (`max-height: 760px`) compacts the board and
  tiles and puts Halbzeit beside Spiel beenden. Below `900px` the log never
  shrinks under two entries (`--log-min`); if the controls need the rest, the
  shell scrolls instead of clipping them.
- The score board follows its own width, not the window's (`@container board`):
  below 480px the ball badge is only its icon, below 400px the name moves under
  the crest. The timeout circles stay beside the team button, never on top of
  it. `.teamball` is the board's team button; `.teampick` belongs to the
  penalty sheet.
- A log row is one touch target high: time, edit and undo sit on one line
  (the time moves above the buttons below `360px`). The saved strip sits below
  the log in the flow, never over its rows.
- `Sheet wide` (the penalty form) opens ~960px wide in two columns from
  `1280px`; every other dialog stays 680px.
- At `1280px`, Tracking adds the Spielinfo column and moves the log to the
  right. Fine-pointer desktops also show keyboard hints: **T**, **S**, **1–6**,
  **8–0**, **B** and **Ctrl/Cmd+Z**. `useTrackingShortcuts` guards dialogs, form
  fields and read-only games.
- The action tiles keep their own height (`--action-tile`, 104px / 116px) and
  only shrink on short windows; the free height of a tall screen stays below
  the controls instead of stretching them.
- Large desktops scale the whole app: `body` is zoomed by `--ui-scale`
  (1.25 / 1.5 / 1.75 / 2), stepped so the 1376×860 wide layout always fits.
  Zoom scales viewport units too, so every `vh`/`vw`/`dvh` in `app.css` must be
  divided by `var(--ui-scale)`. Breakpoints and `matchMedia` are unaffected.
- A team is one row: possession on the left (it takes the remaining width and
  shortens a long name with an ellipsis), its timeout on the right with the
  used budget (`1/2`). Both are at least `--touch` (44px) wide and high at every
  breakpoint; the timeout is one tap for either team and never a second row.
  The **Auszeit** tile in the action grid opens the same dialog (with a team
  switch inside) for officials who look for a labelled button, and carries the
  possession team's `used/perHalf` badge the Spielzeit tile used to show.
- Two-step buttons (`useArmed`, `ARM_MS` = 10s): the first tap arms a button in
  place (`.is-armed`: same box, the second action as its label, a draining
  bar), a second tap within the window runs it. The first tap follows what an
  entry needs: nothing more → save (Turnover); only an optional jersey → save,
  then "Nr. ergänzen" (1st Down, Interception; keys **1**/**3** twice); a
  required input → its sheet (touchdown, Spielzeit, Auszeit, Strafe, Safety,
  Overtime); a confirmation → arm (Halbzeit, staff "Spiel übernehmen"). A
  replacement keeps the replaced row's team and never moves the ball again.
  Undo is not a second tap: it stays in the log. While an extra point is open
  the tiles and Halbzeit are locked.
- The shell tokens live in `src/styles/tokens.css`; all visual rules use the
  existing light, sun and dark theme tokens. Responsive rules are at the end of
  `src/styles/app.css`.

## Start confirmation

- `components/sheets/StartConfirmation.tsx` restates each crew slot's
  `licence`, built by `useCrewSetup.ts` from the preparation screen's
  `licenceOf(slot)` verdict and labels (no second licence logic). In the popup
  a valid licence is green (`--away-text`), expired, not yet valid (`gültig ab`,
  from the API's `valid_from`) and linked `keine Lizenz` are red (`--home-text`), unknown and free-text `keine Lizenz` stay neutral
  (`--muted`), and empty slots show no status. The preparation screen's chip
  colours (`LICENCE_TONE` / `.lic-*`) stay unchanged. Licence problems still
  appear in the summary and never block starting.

## Finalise

- A tied game whose `stage_category` is `final` or `placement` warns that the
  games waiting for its winner stay empty, points to the overtime and needs one
  extra confirmation (`isTiedKnockout` in `screens/Finalize.tsx`). It never
  blocks. The category comes with the games-list row, so it also works from the
  offline snapshot; a snapshot without it shows no warning.

## Event names

- The app spells no event name itself. `src/app/vocabulary.ts` reads the
  vocabulary `ls-client` generates from the sport definition: compare stored
  rows with `WIRE.<code>`, switch on `codeOf(row.event)`, show `LABEL.<code>`.
- Wire names are stored data (`TeamLog.event`) and stay byte-identical; the
  tests under `src/__tests__/vocabulary/` pin them and every rendered label.
- Two names live outside the vocabulary: the old app's bare `LEGACY_SAFETY`
  row and the `START_OVERTIME` submission.

## Offline writes

- A queued op can name the op whose action it completes (`originId`). A
  turnover/touchdown/interception writes the visible entry and then its
  possession flip; undo removes the entry and exactly that flip, never a
  manual possession change. The flip's `originId` is set at enqueue time from
  `GameSession.lastOpId()`.
- A queued op also remembers the signed-in username (`recordedBy`,
  `session/actor.ts`). The server keeps `request.user` as the author and stores
  a differing name as the unverified `offline_recorded_by` (plus the verified
  `offline_sent_by`) in the event payload; the log row shows
  "erfasst von X, gesendet von Y".
- A phone that lost the lock while holding entries is *stranded*: the strip
  names the count and says they are not in the official record, the list opens
  in one tap (`components/StrandedEntries.tsx`, kept on the device), and the
  main score is the server's while the device's own number is labelled as not
  official (`session/stranded.ts`). This is display only — delivering, retrying
  or dropping stranded entries is the open Q4 take-over decision.
- A write the server refuses with a **403 after a role change** (R64) is
  terminal: `offline/sync/conflict.ts` classifies it as `refused`, the outbox
  keeps it out of the FIFO and `retry` never requeues it, so it is never
  replayed. `components/RefusedWrites.tsx` shows it with its game and the
  gameday's league on the finalise screen and the games list, and
  `offline/refusal.ts` turns it into the export the official keeps. A payload
  rejection (`400`/`422`) stays a retryable failure; only the 403 is terminal.

## Confirmed passcheck

- A game whose passcheck is confirmed (`Game.passcheck`) may only record the
  jerseys of the gameday snapshot (`GET /api/game/<id>/roster`,
  `PlayerlistGameday.gameday_jersey`): every jersey step is strict (grid,
  keypad and the numeric fallback), and a number outside the selection blocks
  saving instead of warning. The server enforces the same rule on both write
  paths (`/api/game/<id>/events` and `/api/gamelog/<id>`,
  `gamedays/service/jersey_validation.py`), so an offline write synced later
  is refused with a 400 too.
- A duplicated jersey number in the snapshot is ambiguous: the picker leaves it
  out with a warning and the server refuses it. The passcheck has to be fixed.
- The roster is refreshed while the tracking screen is open (every 60s and on
  visibility change), so a passcheck corrected mid-game is picked up.
- Without a confirmed passcheck, entry stays free numeric and no surnames are
  shown.

## Offline scenario tests

`tests/e2e_scenarios/` drives two independent Chromium processes (own profile,
device id, IndexedDB queue and service worker) against one live server. It is
excluded from the default pytest run and from CI; run it locally:

```bash
scripts/run_scorecard_scenarios.sh            # SQLite, headless
scripts/run_scorecard_scenarios.sh --headed   # watch both phones
scripts/run_scorecard_scenarios.sh --mysql    # MariaDB in servyy-test
```

The script rebuilds the bundle first. A failure that names an invariant (I1–
I5) is a product finding, not a harness error; do not weaken it.

## i18n

- Catalogs: `src/i18n/locales/{de,en}/ui.json`. German is the source language and
  the fallback; English is filled alongside it and parity is checked with
  `npm run i18n:check`. Extract new keys with `npm run i18n:extract`.
- Components read `t("ui:…")` from `useTranslation()`; non-React modules
  (session helpers, pure start/crew logic) use `src/i18n/translate.ts`, which
  resolves the active instance.
- The bundle is an IIFE build (no top-level await): `src/i18n/config.ts` exports
  the init promise and `main.tsx` renders once it resolves.
- Detection is cookie -> localStorage -> navigator with German as the fallback:
  the `django_language` cookie wins. The shared language selector is rendered in
  the account menu. API calls send `Accept-Language` through the shared ls-client
  provider wired in `main.tsx`.
- Tests: `setupTests` imports `src/i18n/testConfig` (German default, matching
  the pre-extraction assertions); an English test changes the language
  explicitly. `main.test.tsx` and `src/i18n/__tests__/` pin the wiring.
- Service-worker/offline strings must come from a pre-built JSON bundle, never
  runtime `t()` (the worker has no i18n instance).
- Task 4.5 was split into checkpoints: (a) app shell/session/start confirmation,
  (b) play sheets, (c) `EditSheet` + penalty, (d) settings/offline/device/error
  states, (e) remaining screens; all five are merged.
- Backend catalog: `locale/<language>/LC_MESSAGES/django.po`. Update it with
  `python3 scripts/update_i18n_catalogs.py --app <app>`, never with `makemessages` by hand.
- Conventions: [ADR 0032](../docs/topics/architecture/adr/0032-i18n-strategy.md) and
  [ADR 0033](../docs/topics/architecture/adr/0033-i18n-catalog-keys.md).

## Verify

`npm run verify` runs `test:coverage`, eslint, typecheck/build where declared, and the
Phase 4 diff-scoped frontend branch gate for this app.

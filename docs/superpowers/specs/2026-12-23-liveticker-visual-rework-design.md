# Liveticker v2 visual rework ("Direction B — tabs")

Branch stack base: `feat/liveticker-visuals` (worktree `.worktrees/liveticker-visuals`),
fast-forwarded to `origin/master` on 2026-12-23 (635 commits ahead of the
branch's original base — see "Rebase note" below).

## Rebase note (2026-12-23)

The branch sat 10 days behind master with nothing committed on it yet, so it
was fast-forwarded straight to `origin/master` (no rebase conflicts: zero
local commits). That brought in, among other things: react-i18next across
both `liveticker` and `scorecard_v2` (every user-facing string now comes from
a translation catalog, not a literal), a fan-facing `display_name`/`formerly`
team-name hierarchy (#3267/#3266), push notifications, calendar
subscriptions, gameday notices, and new per-game UI (`FollowTeamButton`,
`ResultCardButton`). The decisions below were re-checked against the current
code, not the 2026-12-13 snapshot the mocks were drafted against; every place
that changed is called out explicitly.

## Intent and why

The liveticker v2 demo (`/liveticker/v2/`) shows the scoreboard and a flat event
list. The user wants it reworked toward Sofascore/Apple Sports: calmer,
score-first, with content split by topic instead of one long feed — while
staying stats-only (no betting content) and still working for games that have
no play-by-play (result only) or only summary data (points, no snap-by-snap
text).

Separately, issue #3038 (Chris's feedback) lists ten small liveticker fixes.
They ride on this rework because most of them touch the same components.

## Goals

- Rework the per-game detail view into three tabs: **Verlauf** (play-by-play,
  today's EventList), **Statistik** (box-score-style summary), **Spielplan**
  (link out to the gameday schedule). This is mock direction B.
- Add a ball-position bar (down & distance, yards to the line to gain) above
  the Verlauf tab for live games that have full play-by-play.
- Ship all ten #3038 liveticker items (list below).
- Degrade gracefully across the three data tiers already modeled in the mocks:
  **result only** (no ticks beyond score), **points only** (summary ticks:
  scores, first downs, penalties, turnovers, timeouts, no play text), **full**
  (play-by-play with spot/down text).

## Non-goals

- The two #3038 **scorecard** items (Kick-Off rename in the scorecard itself;
  official-licence colour in the start popup) — out of scope, scorecard is a
  different app.
- Anything resembling betting odds, predictions, or win probability.
- Changing the polling/SSE transport, the auto-selection logic in `App.tsx`,
  or the gameday/live-strip layout outside the per-game detail view.
- A "mini field bar in the field tabs" variant from the mocks — it was a
  sketch, not requested by #3038 or the mock direction; dropped to keep scope
  to what was asked.

## Anti-goals

- A tab that's empty/broken for a result-only or points-only game. Every tab
  must render something sensible at every data tier, even if that's "noch
  keine Daten."
- Re-parsing event text for anything the backend can send as structured data
  instead. The Statistik tab's first-down/penalty/turnover/timeout counts use
  the exposed `value`/`type` fields, not text parsing. The ball-position bar
  is the one deliberate exception: its spot/down suffix is a fixed,
  documented string format (`scorecard_v2/src/app/drive.ts`), not something
  guessed from free text — see "Decided" below.

## Constraints

- `liveticker/` frontend is JavaScript+Redux for v1, but v2 is TypeScript +
  Context/hooks (`liveticker/src/v2`) — this work is entirely in v2.
  `AGENTS.md` module guide.
- No cross-app source imports (ESLint boundary rule): the scorecard_v2 icon
  set and CSS tokens referenced in #3038 ("analog Scorecard") cannot be
  imported directly — they're a visual reference to recreate inside
  `liveticker/src/v2`, not a dependency to add.
- TDD, 100% branch coverage of changed functions, ESLint zero errors,
  `black`, signed commits — full checklist in root `AGENTS.md`.
- Every user-facing string goes through react-i18next
  (`liveticker/src/i18n/locales/{de,en}/ui.json`), never a component literal
  — the codebase finished that migration during the 635-commit gap. Any new
  label this work adds (Statistik tab headings, stat row labels, icon
  accessible names, tab labels) needs a `de` and `en` catalog entry, not an
  inline string.
- Backend ETag/cache: `liveticker/service/version.py` already aggregates
  `Sum("value")` over every tick for the selection's ETag, so exposing
  `value` on the tick payload needs **no** ETag change — any edit to a tick's
  `value` already busts the cache today, the field just isn't serialized out
  yet.

## Approaches (recap — already decided with the user)

Three interactive mock directions were built and shared as a published
artifact:

- **A — Großer Score**: Apple-Sports-style hero scoreboard, flat sections
  below.
- **B — Mit Reitern**: scoreboard stays, then tabs (Verlauf / Statistik /
  Spielplan) below it. *Chosen.*
- **C — Behutsam**: minimal evolution of the current v2 layout plus the
  #3038 fixes only.

B was picked because it mirrors Sofascore/Apple Sports' own tab pattern most
directly and gives each data tier its own natural home (an empty Statistik
tab for a result-only game is less jarring than an empty section sitting in
a single long page).

## Decided

- **Tabs live inside `GameDetail`**, replacing the direct
  `Scoreboard` + `EventList` stack with `Scoreboard` + tab bar + active tab
  content. Scoreboard itself is unchanged in position (always visible, not
  inside a tab).
- **Verlauf tab** = today's `EventList`, plus the new ball-position bar
  rendered above it when the game is live (`status` in `1. Halbzeit`/
  `2. Halbzeit`) and has play-by-play (not result-only/points-only tier).
- **Statistik tab** = a summary derived from ticks: scores by quarter/half
  (reuse `halftimeLabel` data), then counts of first downs, penalties,
  turnovers, timeouts per team. Available at the points tier and above
  (needs summary ticks, not just the final score). Result-only games show
  "Noch keine Statistik."
- **Spielplan tab** = a single link to the gameday's schedule page
  (`gamedays` app route `LEAGUE_GAMEDAY_DETAIL`; root `league_manager/urls.py`
  mounts `gamedays.urls` at `/gamedays/`, which defines
  `gameday/<int:pk>/` — the resolved path is `/gamedays/gameday/<pk>/`, not
  `/gameday/<pk>/` as a first read of `gamedays/urls.py` alone suggests),
  built from `game.gameday.id` which the feed already sends. A plain
  absolute-path helper alongside `calendarUrl`/`resultCardUrl` in
  `urlState.ts`, same pattern. No new backend endpoint needed.
- **Statistik/field-bar data completeness**: opening the Statistik tab, or
  showing the field bar, needs every tick of the game, not the default 5.
  Both reuse the existing `toggleAllTicks`/`all` mechanism (today triggered
  only by the "Alle Ereignisse" button) — switching to Statistik, or
  rendering a live full-tier game's Verlauf tab, requests all ticks for that
  game automatically instead of waiting for the user to click the button.
- **Ball-position bar — parser, verified against the real write path (not
  the mock, which generated synthetic structured data and never parsed
  text):** `scorecard_v2/src/app/drive.ts`'s `usePlaySheet.ts` call site
  builds a play row's stored `input` as
  `` `${driveText(next)}${driveSpotText(next, geometry)}` ``, i.e. a fixed
  suffix like `"3rd & M · A11"` or `"1st & G · B6"` (`driveText`:
  `` `${ordinal(down)} & ${goal ? "G" : "M"}` ``; `spotText`: `M`, `` `A${yards}` ``
  or `` `B${yards}` ``, yards possibly `"4,5"` with a German decimal comma).
  `TeamlogSerializer.get_text` appends this `input` after `" - "`, so the
  liveticker tick's `text` ends with exactly that token for every
  `_EVENTS_WITH_INPUT` play type (`pass`, `pass_incomplete`, `run`, `sack`,
  `field_position`) — confirmed shape, not a guess. The frontend parser is
  therefore a single trailing-token regex,
  `/(\d+)(?:st|nd|rd|th) & [GM] · (M|[AB]\d+(?:,\d+)?)$/`, applied to the
  latest matching tick's `text` — **not** a reimplementation of
  `drive.ts`'s series engine (down count, first-down detection, penalty
  spot math all already happened server-side; the ticker only displays the
  already-computed result). A `try` phase (PAT) has no such suffix and is
  excluded from "latest play" detection. Interception spot is handled by
  #3038 item 2's existing text (`"bis B15 · 5 Yards Return"` — already a
  different, simpler format, parsed separately) feeding the next play's
  starting spot, same chaining the mock demonstrated.
  Shows post-play state, chained across plays for the drive line. Home
  always drawn attacking right — a display convention, not the real side of
  the pitch (same as the mocks).
- **Data-tier detection**, needed by PRs 4/6/7 and previously undefined
  anywhere in the codebase (confirmed: no model field, serializer flag, or
  existing helper represents it — it was mocks-only vocabulary). One shared
  frontend helper, computed per game from its loaded ticks:
  - **result only**: `tick_count === 0`.
  - **full**: at least one tick whose `type` is `pass`, `pass_incomplete`,
    `run`, `sack`, or `field_position` — the types that always carry the
    down/distance/spot suffix above.
  - **points only**: ticks exist but none match the "full" rule (only
    scoring, first-down, penalty, turnover, timeout, clock/period ticks).
  This matches the mock's own tier definitions exactly ("Ohne Spielzüge":
  points/first downs/penalties/turnovers/timeouts, no passes/runs/yards/
  field position). The Statistik tab and ball-position bar both gate on
  this helper, computed over *all* loaded ticks for the game (see the
  completeness point below — a 5-tick page would otherwise misclassify a
  full-tier game as points-only before "all ticks" load).
- **#3038 items and their resolution** (re-verified against current master,
  not the pre-rebase snapshot):
  | # | Item | Resolution |
  |---|------|------------|
  | 1 | Anpfiff → Kick-Off | The label is now a catalog entry, not a component literal: change `event.periodStart` in `liveticker/src/i18n/locales/de/ui.json` (currently `"Anpfiff"`) to `"Kick-Off"`. The English catalog already says `"Kickoff"` — unaffected. The `tipoff`/`tipoffTitle` keys ("Anstoß `<time>`"/"Anstoß") are the scheduled kickoff time, a different concept from the log event name — left as is, same reasoning as before. |
  | 2 | Interception spot/return shown as entered | Unchanged by the rebase: add `INTERCEPTION` to `_EVENTS_WITH_INPUT` in `liveticker/api/serializers.py`. No frontend change — `eventDetail()` already renders whatever's in `input`. |
  | 3 | Always show full team name | **Needs a decision, not just an implementation — see "Open question" below.** The rebase added a `display_name` fan-facing hierarchy (#3267): `teamDisplayName()` now resolves `display_name → name → full_name`, and every component (`Scoreboard`, `GameDetail`, `LiveStrip`, `GamedaySection`) already switched to it. `display_name` defaults to the *short* `name` when there's no override, so today's UI shows the short name by design of that newer feature — the opposite of #3038 item 3. |
  | 4 | Coloured team crest | Unchanged by the rebase (scorecard_v2's `.teamlogo-crest`/`tokens.css` side colours are the same). Give `.lt-crest` the same side-based colour treatment, CSS only. |
  | 5 | Coloured point rows in the log | Unchanged (scorecard_v2's `EventLog.tsx` diff since the mocks was only i18n-string wrapping, `row-home`/`row-away` logic is identical). Give `.lt-event` a `lt-event-home`/`lt-event-away` modifier for scoring event types (touchdown, extra_point, overtime_score, safety) only. |
  | 6 | Clearer possession highlight | Football icon (new, drawn like scorecard_v2's, not imported) next to the team name instead of the `ui:scoreboard.possession` text, plus the side colour on the name. New icon's accessible label is a new catalog entry. |
  | 7 | Inactive field tabs flash on points | `highlighted` already covers every game, not just the selected one (`LivetickerContext.applyGames` keys it `${game.gameId}:${tickIdentity}` across the whole payload) — no diffing change needed. The gap is wiring: `GamedaySection` doesn't pass `highlighted` to `LiveStrip` today. Pass it through; `LiveStrip` flags a tab when one of its game's ticks has a highlighted identity *and* that tick's `type` is a scoring type (`touchdown`, `extra_point`, `overtime_score`, `safety`). |
  | 8 | Second half shown only once started | `halftimeLabel` (now i18n-wrapped, same logic) still prints the second-half line as soon as `sh` is non-null (always `0`, never `null`, pre-second-half). Gate the second-half column on `game.status` being `2. Halbzeit` or `beendet`, not on `sh !== null` — reading (1) of the open question, same as before the rebase. |
  | 9 | Link to Spielplan | The new Spielplan tab (see above) — no separate link needed elsewhere. |
  | 10 | Event icons like scorecard_v2 | Unchanged by the rebase. New small icon set inside `liveticker/src/v2` (cross-app boundary rule still applies), mapped from `BackendType` the same way `EVENT_META.code` is today; `.lt-code`'s two-letter text becomes an icon, the code becomes its accessible (catalog) label. |

  `FollowTeamButton` and `ResultCardButton` (new since the mocks, sit between
  `Scoreboard` and `EventList` in `GameDetail.tsx` today) are **not** part of
  any #3038 item or the tab restructure; they stay above the tab bar,
  visible regardless of the active tab, next to the scoreboard where they
  are now (my call — they're per-game actions, not Verlauf content).

- **Backend changes, summarized:**
  - Add `INTERCEPTION` to `_EVENTS_WITH_INPUT` (#3038 item 2).
  - Expose `TeamlogSerializer`'s already-selected `value` field on the tick
    (`Tick.value: number | null` in `types.ts`) — not required by any single
    #3038 item, but the Statistik tab's first-down/penalty/turnover/timeout
    counts are far more reliable reading `value`/`type` than re-parsing
    rendered text, and it was already flagged as a backend gap while
    drafting mocks.
  - No other backend/API shape changes; `getAllTicksFor` already exists and
    is reused as-is.

## Resolved — team name priority

**#3038 item 3 ("always show full team name") vs. the `display_name` fan
hierarchy (#3267).** Decided: `teamDisplayName()` changes from
`display_name → name → full_name` to `display_name → full_name → name`. A
team with a fan-facing `display_name` keeps showing it; every other team now
shows its full name instead of the short one. One shared helper in
`format.ts`, so this is a single-point change that every per-game view
(`Scoreboard`, `GameDetail`, `LiveStrip`, `GamedaySection`) picks up
automatically — no call-site changes needed. Goes in PR 2.

## PR stack

Built and reviewed as a stack of focused PRs (the repo's usual pattern —
`merging-stacks` skill), each stacked on the previous branch:

1. **Backend**: `value` on the tick, `INTERCEPTION` in `_EVENTS_WITH_INPUT`,
   `Tick.value` in `types.ts`. Smallest, unblocks the Statistik tab.
2. **Polish pass** (#3038 items 1, 3, 4, 5, 6, 8, 9-minus-tab): full name,
   crest colour, point-row colour, possession highlight, Kick-Off rename,
   halftime-column gating — all inside the current layout, no structural
   change yet.
3. **Icons** (#3038 item 10): new icon set, swapped into `EventList`'s
   `.lt-code`.
4. **Tabs** (direction B structure): `GameDetail` grows a tab bar; Verlauf
   tab = today's `EventList`; Spielplan tab = the schedule link; Statistik
   tab exists but can start as a stub (counts only, no bar) if useful to
   split further — implementer's call whether to fold Statistik content into
   this PR or PR 6.
5. **Field-tab flash** (#3038 item 7): wiring + a scoring-type check, no
   dependency on 2/3/4.
6. **Ball-position bar**: the spot/down-text parser (regex against the
   verified `drive.ts` output format — see "Decided" above), the data-tier
   helper, and the bar's rendering in the Verlauf tab.
7. **Statistik tab content**: box-score-style summary, all three data tiers
   (reuses PR 6's data-tier helper).

PRs 1–3 are independent of each other and of the tab restructure; 4 depends
on 1 (types) landing; 5 depends on 2; 6 and 7 depend on 4 (need the tab
shell) and on 1 (need `value`). 7 depends on 6 for the shared data-tier
helper (or they land together — implementer's call).

## What's left to the builder

- Exact Statistik tab layout/ordering of stat rows beyond "scores by half,
  then the four counts" — follow the mock's "Statistik" panel.
- Whether PR 4 includes a stub or full Statistik tab (noted above).
- Exact flash animation/duration for #3038 item 7 — reuse whatever
  transition `.lt-event-new` already uses for new-tick highlighting if one
  exists, for visual consistency.
- Icon shapes for item 10 — reuse the football/arrow/flag/etc. silhouettes
  already sketched in `scorecard_v2/src/components/icons.tsx` as a visual
  reference (not an import) is fine; they're generic sport glyphs, not
  branded assets.

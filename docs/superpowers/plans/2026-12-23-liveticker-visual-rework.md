# Liveticker v2 visual rework (direction B) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rework the liveticker v2 per-game view into three tabs (Verlauf / Statistik / Spielplan), add a ball-position bar for live full-play-by-play games, and ship all ten liveticker items from issue #3038 — all three data tiers (result-only / points-only / full) degrading gracefully.

**Architecture:** Entirely inside `liveticker/src/v2` (TypeScript/Context) plus two small `liveticker/api`/`liveticker/service` backend changes. Seven stacked PRs, each independently working software: backend data exposure, a visual polish pass, an icon set, the tab shell, a tab-flash fix, the ball-position bar, and the Statistik tab's content.

**Tech Stack:** Django REST Framework (backend), React + TypeScript + Context/hooks + react-i18next (frontend), Vitest/RTL.

**Spec:** `docs/superpowers/specs/2026-12-23-liveticker-visual-rework-design.md`

## Global Constraints

- Branch `feat/liveticker-visuals`, worktree `.worktrees/liveticker-visuals`. Commit with `git commit -s` (DCO).
- TDD: failing test first, then the minimal implementation, for every task.
- 100% branch coverage of every function created or changed; ESLint zero errors; `black .` on Python changes.
- Every user-facing string goes through react-i18next: add matching keys to **both** `liveticker/src/i18n/locales/de/ui.json` and `liveticker/src/i18n/locales/en/ui.json` whenever a task adds one — never an inline string in a component.
- No cross-app source imports: `liveticker/src/v2` may not import from `scorecard_v2`. Its icon set, CSS tokens and `drive.ts` are a visual/format reference to recreate, never a dependency.
- `teamDisplayName()` resolves `display_name → full_name → name` (not the pre-rebase `display_name → name → full_name`).
- Data tier for a game, computed over its **loaded** ticks: `result` if `tick_count === 0`; `full` if any loaded tick's `type` is `pass`, `pass_incomplete`, `run`, or `sack`, or `field_position`; else `points`.
- A play tick's down/distance/spot suffix (when present) matches
  `/(\d+)(?:st|nd|rd|th) & [GM] · (M|[AB]\d+(?:,\d+)?)$/` against `tick.text` (verified against `scorecard_v2/src/app/drive.ts`'s `driveText`/`spotText`, not guessed).
- The gameday schedule page's real path is `/gamedays/gameday/<id>/` (root `league_manager/urls.py` mounts `gamedays.urls` at `/gamedays/`, which itself defines `gameday/<int:pk>/` — the bare `/gameday/<id>/` some earlier notes used is wrong).
- `liveticker/service/version.py`'s ETag already sums `TeamLog.value` — exposing `value` on the tick payload needs no ETag change.

## Review Focus

- A game with `tick_count > 0` but none of the "full" tier types and no scoring ticks either (only `clock`/`timeout`/`penalty`) — must classify as `points`, not crash the Statistik counts, and hide the ball bar. (Task 11, Task 15)
- A tick whose `text` has no down/distance suffix (an older `field_position` row from before this format, or any non-play tick) — the parser must return `null`, and the bar must hide instead of throwing. (Task 12, Task 13)
- A `status` flip from `1. Halbzeit` to `2. Halbzeit` while `sh` is still `0` — the second-half column must appear exactly when `status` says so, tested in both directions. (Task 4)
- Two teams whose `full_name`s share a prefix (the existing `teamBadges` dedup logic, previously fed `name`, now fed `full_name` when no `display_name` is set) — badges must still produce two distinct initials. (Task 2)
- A non-selected live game's newly-highlighted tick is a non-scoring type (e.g. `timeout`) while another game's scoring tick also just arrived — only the scoring one's tab flashes. (Task 10)

---

### Task 1: Backend — expose tick `value`, fix interception input

**Files:**
- Modify: `liveticker/api/serializers.py`
- Modify: `liveticker/src/v2/types.ts`
- Test: `liveticker/tests/api/test_serializers.py`

**Interfaces:**
- Produces: `TeamlogSerializer` output gains a `"value"` key (`int | None`, from `TeamLog.value`); `_EVENTS_WITH_INPUT` includes `INTERCEPTION`; frontend `Tick.value?: number | null`.

- [ ] **Step 1: Write the failing tests** in `TestTeamlogSerializer` (`liveticker/tests/api/test_serializers.py`):

```python
def test_value_field_is_serialized(self):
    ref_now = datetime(2026, 8, 15, 12, 0, 0, tzinfo=UTC)
    created_time = datetime(2026, 8, 15, 8, 5, 0, tzinfo=UTC)
    entry = TestTeamlogSerializer.create_some_teamlog(
        value=6, created_time=created_time
    )
    serializer = TeamlogSerializer(
        instance=[entry], home_team="name of team", ref_now=ref_now, many=True
    )
    assert serializer.data[0]["value"] == 6

def test_interception_input_is_included(self):
    ref_now = datetime(2026, 8, 15, 12, 0, 0, tzinfo=UTC)
    created_time = datetime(2026, 8, 15, 8, 5, 0, tzinfo=UTC)
    entry = TestTeamlogSerializer.create_some_teamlog(
        event="Interception",
        player=87,
        input="bis B15 · 5 Yards Return",
        created_time=created_time,
    )
    serializer = TeamlogSerializer(
        instance=[entry], home_team="name of team", ref_now=ref_now, many=True
    )
    assert serializer.data[0]["text"] == "Interception: #87 - bis B15 · 5 Yards Return"
```

- [ ] **Step 2: Run to verify both fail**

Run: `pytest liveticker/tests/api/test_serializers.py -v`
Expected: `test_value_field_is_serialized` FAILs (`KeyError`/missing `"value"`); `test_interception_input_is_included` FAILs (text has no `" - bis B15..."` suffix).

- [ ] **Step 3: Implement**

In `liveticker/api/serializers.py`: import `INTERCEPTION` from `gameevents.service.vocabulary` and add it to the `_EVENTS_WITH_INPUT` frozenset. Add `value = SerializerMethodField()` to `TeamlogSerializer` with `def get_value(self, obj: dict): return obj[self.VALUE]`.

- [ ] **Step 4: Fix every pre-existing exact-dict tick assertion**

Run `grep -rn '"text":\|"type":\|"time":' liveticker/tests/api/test_serializers.py liveticker/tests/api/test_views.py liveticker/tests/service/test_liveticker_service.py` and add the matching `"value": <int|None>` key to every dict literal it finds (including `test_default_works`, whose fixture defaults `value=1`).

- [ ] **Step 5: Run the full file(s) touched and verify all pass**

Run: `pytest liveticker/tests/api/test_serializers.py liveticker/tests/api/test_views.py liveticker/tests/service/test_liveticker_service.py -v`
Expected: PASS

- [ ] **Step 6: Add the frontend type** — in `liveticker/src/v2/types.ts`, add `value?: number | null;` to the `Tick` interface (optional: existing test fixtures across `__tests__/` build `Tick` literals without it and must keep compiling).

- [ ] **Step 7: `black .` and commit**

```bash
black liveticker/api/serializers.py
git add liveticker/api/serializers.py liveticker/tests/api/test_serializers.py liveticker/tests/api/test_views.py liveticker/tests/service/test_liveticker_service.py liveticker/src/v2/types.ts
git commit -s -m "feat(liveticker): expose tick value and interception input"
```

---

### Task 2: Frontend — team name priority (`display_name → full_name → name`)

**Files:**
- Modify: `liveticker/src/v2/format.ts`
- Test: `liveticker/src/v2/__tests__/format.test.ts`

**Interfaces:**
- Produces: `teamDisplayName(team: Pick<Team, "display_name" | "name" | "full_name">): string` (same signature, new priority).

- [ ] **Step 1: Write the failing tests**

```ts
it("falls back to full_name before the short name when display_name is unset", () => {
  expect(
    teamDisplayName({ display_name: undefined, name: "Wall", full_name: "Walldorf Wanderers" }),
  ).toBe("Walldorf Wanderers");
});

it("still prefers display_name when a team has one", () => {
  expect(
    teamDisplayName({ display_name: "Wanderers", name: "Wall", full_name: "Walldorf Wanderers" }),
  ).toBe("Wanderers");
});

it("keeps distinct badge initials when fed full names with a shared prefix", () => {
  const badges = teamBadges("Walldorf Wanderers", "Walldorf Warriors");
  expect(badges.home).not.toBe(badges.away);
});
```

- [ ] **Step 2: Run to verify the first fails**

Run: `npm --prefix liveticker run test:run -- format.test.ts`
Expected: FAIL on the first test (today returns `"Wall"`); the other two already pass (document the pre-existing-safe case).

- [ ] **Step 3: Implement**

In `format.ts`, change `teamDisplayName` to `team.display_name?.trim() || team.full_name || team.name`.

- [ ] **Step 4: Run and verify pass**

Run: `npm --prefix liveticker run test:run -- format.test.ts`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add liveticker/src/v2/format.ts liveticker/src/v2/__tests__/format.test.ts
git commit -s -m "fix(liveticker): show a team's full name before its short name"
```

---

### Task 3: Frontend — "Kick-Off" German label (#3038 item 1)

**Files:**
- Modify: `liveticker/src/i18n/locales/de/ui.json`
- Test: `liveticker/src/v2/__tests__/eventMetaLabels.test.ts`

**Interfaces:**
- Consumes: `eventMeta(type)` from `eventTypes.ts` (unchanged signature).

- [ ] **Step 1: Write the failing test** — add a case asserting that with the `de` locale active, `eventMeta("period_start").label === "Kick-Off"` (follow this file's existing pattern for switching/asserting locale; mirror an existing case in the same file for the exact setup calls).

- [ ] **Step 2: Run to verify it fails**

Run: `npm --prefix liveticker run test:run -- eventMetaLabels.test.ts`
Expected: FAIL (current value is `"Anpfiff"`).

- [ ] **Step 3: Implement** — in `liveticker/src/i18n/locales/de/ui.json`, change the `event.periodStart` value from `"Anpfiff"` to `"Kick-Off"`. Leave `en/ui.json` (`"Kickoff"`) and the `tipoff`/`tipoffTitle` keys in both locales untouched.

- [ ] **Step 4: Run and verify pass**

Run: `npm --prefix liveticker run test:run -- eventMetaLabels.test.ts`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add liveticker/src/i18n/locales/de/ui.json liveticker/src/v2/__tests__/eventMetaLabels.test.ts
git commit -s -m "fix(liveticker): rename Anpfiff to Kick-Off"
```

---

### Task 4: Frontend — gate the second-half column on game status (#3038 item 8)

**Files:**
- Modify: `liveticker/src/v2/format.ts`
- Modify: `liveticker/src/v2/components/Scoreboard.tsx`
- Test: `liveticker/src/v2/__tests__/format.test.ts`

**Interfaces:**
- Produces: `halftimeLabel(home, away, status: string): string` (new third parameter).
- Consumes (unchanged elsewhere): nothing else calls `halftimeLabel` except `Scoreboard.tsx` and `GamedaySection.tsx`'s `ResultsSection` — both pass-through, both already have a `game.status` in scope.

- [ ] **Step 1: Write the failing tests**

```ts
it("hides the second half while the first half is still live", () => {
  expect(halftimeLabel({ fh: 7, sh: 0 }, { fh: 0, sh: 0 }, "1. Halbzeit")).toBe(
    "1. HZ 7:0",
  );
});

it("shows the second half once it is live", () => {
  expect(halftimeLabel({ fh: 7, sh: 0 }, { fh: 0, sh: 0 }, "2. Halbzeit")).toBe(
    "1. HZ 7:0 · 2. HZ 0:0",
  );
});

it("shows the second half once the game is final", () => {
  expect(halftimeLabel({ fh: 7, sh: 3 }, { fh: 0, sh: 6 }, "beendet")).toBe(
    "1. HZ 7:0 · 2. HZ 3:6",
  );
});
```

- [ ] **Step 2: Run to verify the first two fail**

Run: `npm --prefix liveticker run test:run -- format.test.ts`
Expected: FAIL (today's version shows "2. HZ 0:0" as soon as `sh !== null`, i.e. always).

- [ ] **Step 3: Implement** — add a `status: string` parameter to `halftimeLabel`; only push the second-half `parts` entry when `status === "2. Halbzeit" || status === "beendet"`. Update both call sites (`Scoreboard.tsx`'s `halftimeLabel(game.home, game.away)` and `GamedaySection.tsx`'s in `ResultsSection`) to pass `game.status`.

- [ ] **Step 4: Run and verify pass**

Run: `npm --prefix liveticker run test:run -- format.test.ts`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add liveticker/src/v2/format.ts liveticker/src/v2/components/Scoreboard.tsx liveticker/src/v2/components/GamedaySection.tsx liveticker/src/v2/__tests__/format.test.ts
git commit -s -m "fix(liveticker): show the second half score only once it started"
```

---

### Task 5: Frontend — coloured crest + possession icon (#3038 items 4, 6)

**Files:**
- Create: `liveticker/src/v2/icons.tsx`
- Modify: `liveticker/src/v2/components/Scoreboard.tsx`
- Modify: `liveticker/src/v2/styles.css`
- Modify: `liveticker/src/i18n/locales/{de,en}/ui.json`
- Test: `liveticker/src/v2/__tests__/components.test.tsx` (existing Scoreboard cases)

**Interfaces:**
- Produces: `icons.tsx` exports `Football(props: { size?: number; className?: string })` — a stroke-only inline SVG matching the visual weight of `scorecard_v2/src/components/icons.tsx`'s `Football` (same silhouette is fine to recreate; do not import it).
- `Scoreboard.tsx`'s `TeamSide` renders `<Football aria-hidden />` plus `{t("ui:scoreboard.possession")}` instead of the possession text alone.

- [ ] **Step 1: Write the failing test** — in the existing Scoreboard test block, assert that the possessing team's `TeamSide` renders an `svg` inside the possession paragraph (query by the paragraph's existing selector/class, then `.querySelector("svg")`).

- [ ] **Step 2: Run to verify it fails**

Run: `npm --prefix liveticker run test:run -- components.test.tsx`
Expected: FAIL (no `svg` present today).

- [ ] **Step 3: Implement** — create `icons.tsx` with a shared `Svg` wrapper (20px, `currentColor`, `aria-hidden`) and a `Football` icon, following the structure already used for this in the codebase's visual reference (`scorecard_v2/src/components/icons.tsx`, recreated, not imported). In `Scoreboard.tsx`, render `<Football size={14} />` before the possession text inside the `<p className="lt-possession">`. In `styles.css`, add colour rules keyed off the existing `.lt-team-home .lt-crest` / `.lt-team-away .lt-crest` selectors (home `#c0392b`, away `#198754` — the same values `scorecard_v2/src/styles/tokens.css` uses for `--home`/`--away`) and give `.lt-team-home .lt-possession`/`.lt-team-away .lt-possession` the matching text colour.

- [ ] **Step 4: Run and verify pass**

Run: `npm --prefix liveticker run test:run -- components.test.tsx`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add liveticker/src/v2/icons.tsx liveticker/src/v2/components/Scoreboard.tsx liveticker/src/v2/styles.css liveticker/src/v2/__tests__/components.test.tsx
git commit -s -m "feat(liveticker): coloured crest and a clearer possession indicator"
```

---

### Task 6: Frontend — coloured scoring rows in the event log (#3038 item 5)

**Files:**
- Modify: `liveticker/src/v2/components/EventList.tsx`
- Modify: `liveticker/src/v2/styles.css`
- Test: `liveticker/src/v2/__tests__/components.test.tsx` (existing EventList cases)

**Interfaces:**
- Produces: a scoring tick's `<li>` gains `lt-event-home` or `lt-event-away` alongside the existing `lt-event`/`lt-event-new` classes. Scoring types: `touchdown`, `extra_point`, `overtime_score`, `safety`.

- [ ] **Step 1: Write the failing test** — a touchdown tick on `"home"` renders `<li class="lt-event lt-event-home">`; a `first_down` tick on `"home"` does not get `lt-event-home`.

- [ ] **Step 2: Run to verify it fails**

Run: `npm --prefix liveticker run test:run -- components.test.tsx`
Expected: FAIL

- [ ] **Step 3: Implement** — in `EventList.tsx`, compute `const scoring = new Set(["touchdown", "extra_point", "overtime_score", "safety"])` at module scope; build the `<li>` className from `lt-event`, the existing new-tick modifier, and (when `scoring.has(tick.type) && tick.team`) `` `lt-event-${tick.team}` ``. Add `.lt-event-home`/`.lt-event-away` background-wash rules to `styles.css` (reuse the same home/away wash tokens as Task 5).

- [ ] **Step 4: Run and verify pass**

Run: `npm --prefix liveticker run test:run -- components.test.tsx`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add liveticker/src/v2/components/EventList.tsx liveticker/src/v2/styles.css liveticker/src/v2/__tests__/components.test.tsx
git commit -s -m "feat(liveticker): colour scoring rows in the event log"
```

---

### Task 7: Frontend — event icons replace the two-letter code (#3038 item 10)

**Files:**
- Modify: `liveticker/src/v2/icons.tsx`
- Modify: `liveticker/src/v2/eventTypes.ts`
- Modify: `liveticker/src/v2/components/EventList.tsx`
- Test: `liveticker/src/v2/__tests__/eventTypes.test.ts`, `liveticker/src/v2/__tests__/components.test.tsx`

**Interfaces:**
- Produces: `icons.tsx` grows icons for every `BackendType` kind actually needed visually (`Football` already exists from Task 5; add `PlusCircle`, `Flag`, `Interception`, `ArrowRight`, `Shield`, `Clock`, `Stopwatch`, `Play`, `Whistle` — same set `scorecard_v2`'s `KIND_ICON` uses, recreated). `eventTypes.ts` exports `eventIcon(type: string): ComponentType<IconProps>` mapping every `BackendType` to one of them (fallback `Whistle` for `other`).

- [ ] **Step 1: Write the failing tests**

```ts
// eventTypes.test.ts
it("maps touchdown to the Football icon", () => {
  expect(eventIcon("touchdown")).toBe(Football);
});
it("falls back to Whistle for an unknown type", () => {
  expect(eventIcon("not_a_real_type")).toBe(Whistle);
});
```

```ts
// components.test.tsx
it("renders an icon instead of the letter code", () => {
  // render an EventList with one touchdown tick; assert the row's
  // icon slot contains an svg and no longer the literal "TD" text
});
```

- [ ] **Step 2: Run to verify all fail**

Run: `npm --prefix liveticker run test:run -- eventTypes.test.ts components.test.tsx`
Expected: FAIL (`eventIcon` doesn't exist yet; `.lt-code` still renders text).

- [ ] **Step 3: Implement** — add the remaining icon components to `icons.tsx` (stroke-only SVGs, same conventions as `Football`). In `eventTypes.ts`, add `const EVENT_ICON: Record<BackendType, ComponentType<IconProps>>` using this exact mapping (one icon covers several types, same reuse `scorecard_v2`'s `KIND_ICON` makes):

  | BackendType(s) | Icon |
  |---|---|
  | `touchdown` | `Football` |
  | `extra_point`, `overtime_score` | `PlusCircle` |
  | `penalty` | `Flag` |
  | `interception` | `Interception` |
  | `first_down` | `ArrowRight` |
  | `safety` | `Shield` |
  | `timeout` | `Clock` |
  | `clock` | `Stopwatch` |
  | `pass`, `pass_incomplete`, `run`, `sack`, `field_position` | `Play` |
  | `turnover`, `challenge`, `period_start`, `period_half`, `period_overtime`, `period_end`, `other` | `Whistle` |

  Export `eventIcon(type)` with the same `?? EVENT_ICON.other` fallback `eventMeta` uses. In `EventList.tsx`, replace `<span className="lt-code">{meta.code}</span>` with `<span className="lt-code"><Icon aria-hidden /></span>` where `const Icon = eventIcon(tick.type)`; keep `meta.code` as the `aria-label` on that span so the accessible name survives.

- [ ] **Step 4: Run and verify pass**

Run: `npm --prefix liveticker run test:run -- eventTypes.test.ts components.test.tsx`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add liveticker/src/v2/icons.tsx liveticker/src/v2/eventTypes.ts liveticker/src/v2/components/EventList.tsx liveticker/src/v2/__tests__/eventTypes.test.ts liveticker/src/v2/__tests__/components.test.tsx
git commit -s -m "feat(liveticker): icons for the event log instead of letter codes"
```

---

### Task 8: Frontend — tab shell in `GameDetail` (direction B structure)

**Files:**
- Create: `liveticker/src/v2/components/GameTabs.tsx`
- Modify: `liveticker/src/v2/components/GameDetail.tsx`
- Modify: `liveticker/src/v2/styles.css`
- Modify: `liveticker/src/i18n/locales/{de,en}/ui.json`
- Test: `liveticker/src/v2/__tests__/GameTabs.test.tsx`

**Interfaces:**
- Produces: `GameTabs({ game, allExpanded, onToggleAll, highlighted }: GameTabsProps)` — owns its own `useState<"log" | "stats" | "schedule">("log")`, renders a `role="tablist"` nav (labels `ui:tabs.log` / `ui:tabs.stats` / `ui:tabs.schedule`, new catalog keys) and the active panel: `"log"` → today's `<EventList ... />` (same props `GameDetail` passes it today); `"stats"` → a placeholder `<p>{t("ui:tabs.statsComingSoon")}</p>` (Task 15 replaces this); `"schedule"` → rendered by Task 9, stub `null` for now.
- Consumes: `EventList`'s existing prop shape, unchanged.

- [ ] **Step 1: Write the failing tests**

```tsx
it("shows Verlauf by default and switches to Statistik on click", () => {
  render(<GameTabs game={game} allExpanded={false} onToggleAll={() => {}} />);
  expect(screen.getByRole("tab", { name: /Verlauf/i })).toHaveAttribute("aria-selected", "true");
  fireEvent.click(screen.getByRole("tab", { name: /Statistik/i }));
  expect(screen.getByRole("tab", { name: /Statistik/i })).toHaveAttribute("aria-selected", "true");
  expect(screen.queryByText(game.ticks[0].text)).not.toBeInTheDocument();
});
```

(Follow the existing RTL render/fixture setup used in `components.test.tsx` for building a `Game` fixture.)

- [ ] **Step 2: Run to verify it fails**

Run: `npm --prefix liveticker run test:run -- GameTabs.test.tsx`
Expected: FAIL (`GameTabs` doesn't exist).

- [ ] **Step 3: Implement** `GameTabs.tsx` as described, following the plain ARIA tabs pattern (no existing component in this codebase does this yet): `role="tablist"` on the nav, `role="tab"` + `aria-selected` on each button, `role="tabpanel"` on the content wrapper. Add `.lt-tabs`/`.lt-tab` CSS. In `GameDetail.tsx`, replace the direct `<EventList ... />` call with `<GameTabs game={game} allExpanded={allExpanded} onToggleAll={onToggleAll} highlighted={highlighted} />`.

- [ ] **Step 4: Run and verify pass**

Run: `npm --prefix liveticker run test:run -- GameTabs.test.tsx components.test.tsx`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add liveticker/src/v2/components/GameTabs.tsx liveticker/src/v2/components/GameDetail.tsx liveticker/src/v2/styles.css liveticker/src/i18n/locales/de/ui.json liveticker/src/i18n/locales/en/ui.json liveticker/src/v2/__tests__/GameTabs.test.tsx
git commit -s -m "feat(liveticker): split the game detail view into tabs"
```

---

### Task 9: Frontend — Spielplan tab (#3038 item 9)

**Files:**
- Modify: `liveticker/src/v2/urlState.ts`
- Modify: `liveticker/src/v2/components/GameTabs.tsx`
- Modify: `liveticker/src/i18n/locales/{de,en}/ui.json`
- Test: `liveticker/src/v2/__tests__/urlState.test.ts`, `liveticker/src/v2/__tests__/GameTabs.test.tsx`

**Interfaces:**
- Produces: `gamedayDetailUrl(gamedayId: number): string` in `urlState.ts`, alongside `calendarUrl`/`resultCardUrl` — returns `` `${window.location.origin}/gamedays/gameday/${gamedayId}/` ``.
- `GameTabs`'s `"schedule"` panel renders `<a href={gamedayDetailUrl(game.gameday.id)}>{t("ui:tabs.scheduleLink")}</a>`.

- [ ] **Step 1: Write the failing tests**

```ts
// urlState.test.ts
it("builds the gameday schedule URL", () => {
  expect(gamedayDetailUrl(42)).toBe(`${window.location.origin}/gamedays/gameday/42/`);
});
```

```tsx
// GameTabs.test.tsx
it("links to the gameday schedule from the Spielplan tab", () => {
  render(<GameTabs game={game} allExpanded={false} onToggleAll={() => {}} />);
  fireEvent.click(screen.getByRole("tab", { name: /Spielplan/i }));
  expect(screen.getByRole("link")).toHaveAttribute(
    "href",
    expect.stringContaining(`/gamedays/gameday/${game.gameday.id}/`),
  );
});
```

- [ ] **Step 2: Run to verify both fail**

Run: `npm --prefix liveticker run test:run -- urlState.test.ts GameTabs.test.tsx`
Expected: FAIL

- [ ] **Step 3: Implement** `gamedayDetailUrl` in `urlState.ts` (same style as `calendarUrl`); wire it into `GameTabs`'s schedule panel.

- [ ] **Step 4: Run and verify pass**

Run: `npm --prefix liveticker run test:run -- urlState.test.ts GameTabs.test.tsx`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add liveticker/src/v2/urlState.ts liveticker/src/v2/components/GameTabs.tsx liveticker/src/i18n/locales/de/ui.json liveticker/src/i18n/locales/en/ui.json liveticker/src/v2/__tests__/urlState.test.ts liveticker/src/v2/__tests__/GameTabs.test.tsx
git commit -s -m "feat(liveticker): link to the gameday schedule from the Spielplan tab"
```

---

### Task 10: Frontend — inactive field tabs flash on points (#3038 item 7)

**Files:**
- Modify: `liveticker/src/v2/components/GamedaySection.tsx`
- Modify: `liveticker/src/v2/components/LiveStrip.tsx`
- Modify: `liveticker/src/v2/styles.css`
- Test: `liveticker/src/v2/__tests__/components.test.tsx` (existing LiveStrip cases)

**Interfaces:**
- Consumes: `highlighted: ReadonlySet<string>` (already produced by `LivetickerContext`, keyed `` `${gameId}:${tickIdentity(tick)}` ``), `tickIdentity` (already exported by `context/LivetickerContext.tsx`).
- Produces: `LiveStrip` gains a `highlighted?: ReadonlySet<string>` prop; a non-selected game's tab gets `lt-live-tab-flash` when one of its ticks is both in `highlighted` and a scoring type.

- [ ] **Step 1: Write the failing test**

```tsx
it("flashes a non-selected tab whose game just scored", () => {
  const scoringTick = games[1].ticks[0]; // type: "touchdown"
  const highlighted = new Set([`${games[1].gameId}:${tickIdentity(scoringTick)}`]);
  render(<LiveStrip games={games} selectedId={games[0].gameId} onSelect={() => {}} highlighted={highlighted} />);
  expect(screen.getAllByRole("button")[1]).toHaveClass("lt-live-tab-flash");
});

it("does not flash for a non-scoring highlighted tick", () => {
  const timeoutTick = games[1].ticks.find((t) => t.type === "timeout")!;
  const highlighted = new Set([`${games[1].gameId}:${tickIdentity(timeoutTick)}`]);
  render(<LiveStrip games={games} selectedId={games[0].gameId} onSelect={() => {}} highlighted={highlighted} />);
  expect(screen.getAllByRole("button")[1]).not.toHaveClass("lt-live-tab-flash");
});
```

- [ ] **Step 2: Run to verify both fail**

Run: `npm --prefix liveticker run test:run -- components.test.tsx`
Expected: FAIL (`LiveStrip` has no `highlighted` prop yet)

- [ ] **Step 3: Implement** — in `LiveStrip.tsx`, add `highlighted?: ReadonlySet<string>` to the props; define `const SCORING = new Set(["touchdown", "extra_point", "overtime_score", "safety"])` at module scope; for each game compute `const flashing = highlighted && game.ticks.some((tick) => SCORING.has(tick.type) && highlighted.has(`${game.gameId}:${tickIdentity(tick)}`))` and add `"lt-live-tab-flash"` to the button's className when true. Import `tickIdentity` from `../context/LivetickerContext`. In `GamedaySection.tsx`, pass `highlighted={highlighted}` to `<LiveStrip>`. Add the `.lt-live-tab-flash` keyframe animation to `styles.css` (reuse the easing/duration of the existing `.lt-event-new`/`lt-event-arrive` keyframe at `styles.css:756-770` for visual consistency).

- [ ] **Step 4: Run and verify pass**

Run: `npm --prefix liveticker run test:run -- components.test.tsx`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add liveticker/src/v2/components/LiveStrip.tsx liveticker/src/v2/components/GamedaySection.tsx liveticker/src/v2/styles.css liveticker/src/v2/__tests__/components.test.tsx
git commit -s -m "feat(liveticker): flash a field tab when it scores while not selected"
```

---

### Task 11: Frontend — data-tier helper

**Files:**
- Create: `liveticker/src/v2/dataTier.ts`
- Test: `liveticker/src/v2/__tests__/dataTier.test.ts`

**Interfaces:**
- Produces: `export type DataTier = "result" | "points" | "full";` and `export function gameDataTier(game: Pick<Game, "tick_count" | "ticks">): DataTier`.

- [ ] **Step 1: Write the failing tests**

```ts
const FULL_TYPES = ["pass", "pass_incomplete", "run", "sack", "field_position"];

it("is result when there are no ticks", () => {
  expect(gameDataTier({ tick_count: 0, ticks: [] })).toBe("result");
});

it("is points when ticks exist but none are play-level", () => {
  expect(
    gameDataTier({
      tick_count: 2,
      ticks: [tickOf("touchdown"), tickOf("timeout")],
    }),
  ).toBe("points");
});

it.each(FULL_TYPES)("is full when a %s tick is present", (type) => {
  expect(gameDataTier({ tick_count: 1, ticks: [tickOf(type)] })).toBe("full");
});
```

(`tickOf(type)` is a tiny local helper building a minimal `Tick`; add it in the test file.)

- [ ] **Step 2: Run to verify all fail**

Run: `npm --prefix liveticker run test:run -- dataTier.test.ts`
Expected: FAIL (module doesn't exist)

- [ ] **Step 3: Implement** `gameDataTier` exactly per the Global Constraints rule above.

- [ ] **Step 4: Run and verify pass**

Run: `npm --prefix liveticker run test:run -- dataTier.test.ts`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add liveticker/src/v2/dataTier.ts liveticker/src/v2/__tests__/dataTier.test.ts
git commit -s -m "feat(liveticker): classify a game's data tier from its ticks"
```

---

### Task 12: Frontend — field-position text parser

**Files:**
- Create: `liveticker/src/v2/fieldPosition.ts`
- Test: `liveticker/src/v2/__tests__/fieldPosition.test.ts`

**Interfaces:**
- Produces:
  ```ts
  export interface FieldSituation {
    down: number;        // 1-4
    goal: boolean;       // true = "& G", false = "& M"
    spot: "M" | { side: "A" | "B"; yards: number };
  }
  export function parseFieldPosition(text: string): FieldSituation | null;
  ```

- [ ] **Step 1: Write the failing tests**

```ts
it("parses a mid-field down and distance", () => {
  expect(parseFieldPosition("Pass: #3 - 7 Yards · QB #9 · 2nd & M · A12")).toEqual({
    down: 2, goal: false, spot: { side: "A", yards: 12 },
  });
});

it("parses a goal-to-go spot at midfield", () => {
  expect(parseFieldPosition("Lauf: #7 - 4 Yards · 1st & G · M")).toEqual({
    down: 1, goal: true, spot: "M",
  });
});

it("parses a German decimal-comma yardage", () => {
  expect(parseFieldPosition("Sack: #52 - -4 Yards · 3rd & M · B4,5")).toEqual({
    down: 3, goal: false, spot: { side: "B", yards: 4.5 },
  });
});

it("returns null when there is no down/spot suffix", () => {
  expect(parseFieldPosition("Auszeit")).toBeNull();
  expect(parseFieldPosition("Touchdown: #28 - Pass #23 · 14 Yards")).toBeNull();
});
```

- [ ] **Step 2: Run to verify all fail**

Run: `npm --prefix liveticker run test:run -- fieldPosition.test.ts`
Expected: FAIL (module doesn't exist)

- [ ] **Step 3: Implement** `parseFieldPosition` using the regex from the Global Constraints section
  (`/(\d+)(?:st|nd|rd|th) & ([GM]) · (M|[AB]\d+(?:,\d+)?)$/`), converting the spot group to the
  `FieldSituation["spot"]` shape (replace a German decimal comma with a dot before `Number()`).

- [ ] **Step 4: Run and verify pass**

Run: `npm --prefix liveticker run test:run -- fieldPosition.test.ts`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add liveticker/src/v2/fieldPosition.ts liveticker/src/v2/__tests__/fieldPosition.test.ts
git commit -s -m "feat(liveticker): parse down, distance and spot from a play tick"
```

---

### Task 13: Frontend — `FieldPositionBar` component and wiring

**Files:**
- Create: `liveticker/src/v2/components/FieldPositionBar.tsx`
- Modify: `liveticker/src/v2/components/GameTabs.tsx`
- Modify: `liveticker/src/v2/styles.css`
- Modify: `liveticker/src/i18n/locales/{de,en}/ui.json`
- Test: `liveticker/src/v2/__tests__/FieldPositionBar.test.tsx`, `liveticker/src/v2/__tests__/GameTabs.test.tsx`

**Interfaces:**
- Consumes: `parseFieldPosition` (Task 12), `gameDataTier` (Task 11).
- Produces: `FieldPositionBar({ game }: { game: Game }): JSX.Element | null` — finds the latest tick (iterating `game.ticks` from the end) whose `team` is set and `parseFieldPosition(tick.text)` is non-null; renders `null` when none is found, the game isn't live (`status` not `1. Halbzeit`/`2. Halbzeit`), or `gameDataTier(game) !== "full"`. When rendering: shows `` `${down}${ordinalSuffix} & ${goal ? "G" : "M"}` ``, the spot (`"M"` or `` `${side}${yards}` ``), the possessing team's name (`teamDisplayName`), and an SVG field with the ball marker at the parsed spot, home always drawn attacking right (a fixed visual convention, not derived from `tick.team`'s real side).

- [ ] **Step 1: Write the failing tests** (FieldPositionBar.test.tsx)

```tsx
it("renders the latest down and distance for a live full-tier game", () => {
  render(<FieldPositionBar game={liveFullTierGame} />);
  expect(screen.getByText(/3rd & M/)).toBeInTheDocument();
});

it("renders nothing for a points-tier game", () => {
  const { container } = render(<FieldPositionBar game={pointsTierGame} />);
  expect(container).toBeEmptyDOMElement();
});

it("renders nothing once the game is final", () => {
  const { container } = render(<FieldPositionBar game={{ ...liveFullTierGame, status: "beendet" }} />);
  expect(container).toBeEmptyDOMElement();
});
```

- [ ] **Step 2: Run to verify all fail**

Run: `npm --prefix liveticker run test:run -- FieldPositionBar.test.tsx`
Expected: FAIL (component doesn't exist)

- [ ] **Step 3: Implement** `FieldPositionBar.tsx` per the Interfaces block; render the down ordinal the same way `scorecard_v2/src/app/drive.ts`'s `ordinal()` does (`down === 1 ? "1st" : down === 2 ? "2nd" : down === 3 ? "3rd" : ` + "`${down}th`" + `` — no separate helper file needed, inline is fine for one call site). Add `.lt-field-bar`/`.lt-field-svg` CSS (home `#c0392b`/away `#198754`, no-run-zone shading, yellow line-to-gain — same visual language as Tasks 5/6's colour tokens). In `GameTabs.tsx`, render `<FieldPositionBar game={game} />` above `<EventList ... />` inside the `"log"` panel (it returns `null` itself when not applicable, so no extra gating needed at the call site).

- [ ] **Step 4: Run and verify pass**

Run: `npm --prefix liveticker run test:run -- FieldPositionBar.test.tsx GameTabs.test.tsx`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add liveticker/src/v2/components/FieldPositionBar.tsx liveticker/src/v2/components/GameTabs.tsx liveticker/src/v2/styles.css liveticker/src/i18n/locales/de/ui.json liveticker/src/i18n/locales/en/ui.json liveticker/src/v2/__tests__/FieldPositionBar.test.tsx liveticker/src/v2/__tests__/GameTabs.test.tsx
git commit -s -m "feat(liveticker): show the ball position and down/distance for live games"
```

---

### Task 14: Frontend — game stats aggregation helper

**Files:**
- Create: `liveticker/src/v2/gameStats.ts`
- Test: `liveticker/src/v2/__tests__/gameStats.test.ts`

**Interfaces:**
- Produces:
  ```ts
  export interface TeamGameStats {
    firstDowns: number;
    penalties: number;
    turnovers: number;
    timeouts: number;
  }
  export function gameStats(game: Pick<Game, "ticks">): { home: TeamGameStats; away: TeamGameStats };
  ```

- [ ] **Step 1: Write the failing test**

```ts
it("counts first downs, penalties, turnovers and timeouts per side", () => {
  const ticks = [
    tickOf("first_down", "home"),
    tickOf("penalty", "away"),
    tickOf("turnover", "home"),
    tickOf("timeout", "home"),
    tickOf("touchdown", "home"), // not counted
  ];
  expect(gameStats({ ticks })).toEqual({
    home: { firstDowns: 1, penalties: 0, turnovers: 1, timeouts: 1 },
    away: { firstDowns: 0, penalties: 1, turnovers: 0, timeouts: 0 },
  });
});
```

- [ ] **Step 2: Run to verify it fails**

Run: `npm --prefix liveticker run test:run -- gameStats.test.ts`
Expected: FAIL (module doesn't exist)

- [ ] **Step 3: Implement** `gameStats` by filtering `game.ticks` on `type`/`team` for the four counted types.

- [ ] **Step 4: Run and verify pass**

Run: `npm --prefix liveticker run test:run -- gameStats.test.ts`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add liveticker/src/v2/gameStats.ts liveticker/src/v2/__tests__/gameStats.test.ts
git commit -s -m "feat(liveticker): aggregate first downs, penalties, turnovers and timeouts"
```

---

### Task 15: Frontend — Statistik tab content (replaces the Task 8 stub)

**Files:**
- Create: `liveticker/src/v2/components/StatistikTab.tsx`
- Modify: `liveticker/src/v2/components/GameTabs.tsx`
- Modify: `liveticker/src/i18n/locales/{de,en}/ui.json`
- Test: `liveticker/src/v2/__tests__/StatistikTab.test.tsx`

**Interfaces:**
- Consumes: `gameDataTier` (Task 11), `gameStats` (Task 14), `halftimeLabel` (Task 4's new signature), `teamDisplayName`.
- Produces: `StatistikTab({ game }: { game: Game }): JSX.Element` — `gameDataTier(game) === "result"` renders `<p>{t("ui:tabs.statsEmpty")}</p>`; otherwise renders the half-by-half score (via `halftimeLabel`) followed by the four `gameStats` counts per team, each team's row labeled with `teamDisplayName`.

- [ ] **Step 1: Write the failing tests**

```tsx
it("shows a placeholder for a result-only game", () => {
  render(<StatistikTab game={resultOnlyGame} />);
  expect(screen.getByText(/Noch keine Statistik/i)).toBeInTheDocument();
});

it("shows first-down counts for a points-tier game", () => {
  render(<StatistikTab game={pointsTierGame} />);
  expect(screen.getByText(/First Downs/i)).toBeInTheDocument();
});
```

- [ ] **Step 2: Run to verify both fail**

Run: `npm --prefix liveticker run test:run -- StatistikTab.test.tsx`
Expected: FAIL (component doesn't exist)

- [ ] **Step 3: Implement** `StatistikTab.tsx` per the Interfaces block; add the `ui:tabs.statsEmpty` / stat-row-label catalog keys. In `GameTabs.tsx`, replace the Task 8 placeholder `<p>{t("ui:tabs.statsComingSoon")}</p>` with `<StatistikTab game={game} />` and drop the now-unused `statsComingSoon` catalog key from both locale files.

- [ ] **Step 4: Run and verify pass**

Run: `npm --prefix liveticker run test:run -- StatistikTab.test.tsx GameTabs.test.tsx`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add liveticker/src/v2/components/StatistikTab.tsx liveticker/src/v2/components/GameTabs.tsx liveticker/src/i18n/locales/de/ui.json liveticker/src/i18n/locales/en/ui.json liveticker/src/v2/__tests__/StatistikTab.test.tsx liveticker/src/v2/__tests__/GameTabs.test.tsx
git commit -s -m "feat(liveticker): show the Statistik tab's box-score summary"
```

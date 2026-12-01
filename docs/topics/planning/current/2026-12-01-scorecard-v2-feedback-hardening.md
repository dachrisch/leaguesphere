# Scorecard v2 — Feedback Hardening & Exact Score Entry

> **Status:** Draft for review (2026-12-01). Nothing here is implemented yet.
> Every PR stays a **draft** until Christian merges.

> **REQUIRED SUB-SKILL:** `executing-plans` (or `subagent-driven-development`)
> to implement this plan task by task.

**Goal:** Close the nine field-feedback gaps from the 2026-12-01 scorecard
review, then add an exact-score entry that writes the official half scores
without inventing a second scoring rule.

**Architecture:** Six frontend-first fixes, one backend endpoint,
and one frontend dialog on top of it. The interception **math** already exists
and is correct (`drive.ts` / `interceptionReturnSpot`); the defect is the
entry orientation in the two interception sheets. The score feature reuses the
existing `Gameresult` + `correction/result` path that already backs a staff
result edit, behind a scorecard-permitted, device-locked endpoint.

**Tech Stack:** React 19 + TypeScript + Vite + vitest (scorecard_v2), Django 6
+ DRF + pytest (gamedays, gameevents), MariaDB/SQLite test DB.

**Source feedback (2026-12-01):**
1. Interception result / field orientation is wrong.
2. “Pass unvollständig ändern”: the defense cannot be selected/deselected.
3. Spielzug step 1 of 3: rename `TD` to `Touchdown`.
4. Penalty search: abbreviations (`IKD`, `il kon de`) do not find “illegaler
   Kontakt Defense”.
5. Challenge text: >380 characters cannot be saved; 250 must work, input must
   stop there.
6. Spielzeit sheet on a phone: the keyboard covers the input.
7. Auszeit popup on a phone: scrolling only works from the header.
8. Browser back / swipe-back leaves the scorecard without confirmation.
9. New feature: tap the score to enter the exact current score, with the
   half-score semantics described in the feedback.

**How to review this document:** read §1 (the six decisions), §2 (PR split,
native `gh stack` chain and touch points) and §12 (test matrix) first; those
three pages are the review.
§4–§11 are the implementation detail for the engineer and can be skimmed per
PR. Every task is RED → GREEN → commit, with exact paths and commands.

---

## 1. Review checklist (decisions to sign off)

| # | Decision | Recommendation | Why it matters |
|---|---|---|---|
| D1 | Interception entry: remove the direct “Ball tot bei” field, or keep it but mirror it? | **Replace it with an optional override in the throwing offence's orientation.** Catch spot + return are the primary inputs; if the official knows the end spot, that override wins and is mirrored on save. | The current field asks in the **new** offence's view, which is exactly the “field turns too early” complaint. An override in the old orientation keeps the field calls possible without turning the field during entry. |
| D2 | Challenge limit storage: widen `TeamLog.input` to 500? | **Yes, 500**, UI/API limit **250**. | `input` is `max_length=100` today; 250 cannot be stored without a migration. 500 leaves room for other text rows. |
| D3 | Penalty matching: explicit aliases or free regex from the UI? | **Explicit aliases + whitespace/punctuation normalisation.** | Predictable, testable, and the penalty definition stays the source of truth. A user-supplied regex would be a new injection/complexity surface. |
| D4 | Exact score: online-only MVP or queued offline op? | **Online-only MVP.** Clear error when offline; no silent queue. | A score set is state-replacing and must order against queued events. A queued `score` op is a separate design decision (see §14, question 3). |
| D5 | Exact score: write a visible log row? | **No row.** Write `Gameresult` and a `correction/result`. | This is how a staff result edit already works; the play-by-play stays untouched. |
| D6 | How does the leave guard relate to #2204, which removed `beforeunload`? | **Popstate only; no `beforeunload`; active only while a game is open (setup/tracking/finalize).** | Re-adding `beforeunload` would reverse #2204 and break `flow.failures.test.tsx:523-534`. The popup the field asked for is the back/swipe confirmation, not a reload prompt. |

If any answer changes, update the matching PR section before implementation.

---

## 2. PR map and native `gh stack`

All eight PRs are **one native `gh stack` stack**, linear, rooted on
`master`, bottom → top in this order. Each PR's base is the branch below it;
PR 1 is based on `master`, PR 8 is the top and is based on PR 7. Keep every PR
a draft; the human merges bottom-up with `gh stack merge`.

```
master
 └── fix/scorecard-play-wizard          PR 1  (items 1, 3)
  └── fix/scorecard-edit-pass-defense   PR 2  (item 2)
   └── feat/scorecard-penalty-aliases   PR 3  (item 4)
    └── fix/scorecard-challenge-limit   PR 4  (item 5)
     └── fix/scorecard-mobile-sheets    PR 5  (items 6, 7)
      └── fix/scorecard-leave-guard     PR 6  (item 8)
       └── feat/scorecard-score-endpoint PR 7  (item 9a)
        └── feat/scorecard-score-dialog  PR 8  (item 9b)  ← top
```

**Stack workflow (non-interactive, per the `gh-stack` skill):**

```bash
git fetch origin --prune
git switch master && git pull --ff-only

# Bottom layer
gh stack init --base master fix/scorecard-play-wizard
# implement + commit PR 1, then add the next layer:
gh stack add fix/scorecard-edit-pass-defense
# implement + commit PR 2 … repeat through PR 8
gh stack add feat/scorecard-score-endpoint
gh stack add feat/scorecard-score-dialog

# Draft PRs for every layer, auto-titled:
gh stack submit --auto
gh stack view --json
```

`gh stack submit --auto` may be run after each added layer for earlier CI
feedback; it updates the existing PRs. Never use plain `gh pr create` for these
eight PRs, never create a second stack, and never merge them yourself. If a
change belongs in a lower layer, check it out, edit there, then
`gh stack rebase --upstack`.

**Touch points to schedule around (not merge conflicts anymore, because the
stack is linear):**

- `EditSheet.tsx`: PR 2 adds the defense picker; PR 4 adds the text
  `maxLength`. Make the change in the branch where the plan puts it; rebase
  upstack.
- `Tracking.test.tsx`: PR 1, PR 2 and PR 8 each adjust an integration case.
- `TrackingSheets.tsx`: PR 2 adds `opponentName`; PR 8 adds `ScoreSheet`.
- `app.css`: PR 5 and PR 8 add rules in separate sections.
- `spieltag-v2.de.md`: PR 1 and PR 8 edit the help topic.
- `App.tsx` / `flow.failures.test.tsx`: PR 6 lands the popstate guard; keep
  the #2204 test green.

**Out of scope for all PRs:** v1 scorecard (`/scorecard/`), liveticker UI,
public snapshot schema, backfilling old rows, changing the event vocabulary.

---

## 3. Verification baseline (every PR)

Run from the worktree root unless stated otherwise.

```bash
# Frontend (scorecard_v2)
npm --prefix scorecard_v2 run test:run        # full suite + coverage
npm --prefix scorecard_v2 run eslint          # zero errors
npm --prefix scorecard_v2 run build           # production bundle

# Backend (only PRs 4, 7; plus gameevents tests for PR 4)
export MYSQL_HOST=$(lxc list servyy-test --format json \
  | jq -r '.[0].state.network.eth0.addresses[] | select(.family=="inet") | .address' | head -n 1)
pytest gamedays gameevents -v
black .

# Diff gates
python3 scripts/check_scope_coverage.py
python3 scripts/check_app_boundaries.py --root .
lint-imports
python3 scripts/check_frontend_branch_coverage.py \
  --coverage scorecard_v2/coverage/coverage-final.json \
  --base origin/master --shard scorecard-v2
python3 scripts/check_branch_coverage.py \
  --coverage coverage.json --base origin/master --shard python-gamedays
```

**DCO:** every commit uses `git commit -s`. A missing `Signed-off-by` blocks
the PR (`.github/workflows/dco.yaml`).

**CI scope reminders:**

- `scorecard_v2/src/**` → `run-scorecard-v2`.
- `gamedays/api/**` → `run-python-live`; `gameevents/**` and
  `gamedays/**` → `run-python-gamedays`.
- A `gamedays/migrations/**` change also runs `run-images`.
- Update `.circleci/scope-mapping.txt` only if a new top-level path appears;
  these PRs do not add one.

---

## 4. PR 1 — Play wizard: `Touchdown` label + interception orientation

**Branch:** `fix/scorecard-play-wizard`
**Feedback:** items 1 and 3
**Depends on:** none
**Size:** M
**Files:**

- Modify: `scorecard_v2/src/components/sheets/PlaySheet.tsx`
- Modify: `scorecard_v2/src/components/sheets/SeriesSheet.tsx`
- Modify: `scorecard_v2/src/components/sheets/PlaySheet.test.tsx`
- Modify: `scorecard_v2/src/components/sheets/SeriesSheet.test.tsx`
- Modify: `scorecard_v2/src/screens/Tracking.test.tsx` (only if the flow text
  asserts `Ball tot bei`)
- Modify: `league_manager/help/content/spieltag-v2.de.md`

**Acceptance criteria:**

- The result grid reads **Touchdown**, not `TD`, on pass and run. The
  three-tile row still fits a 360px phone (wrap the label inside the tile if
  needed; do not shrink the touch target).
- An interception is entered with the **catch spot** and **return yards** in
  the throwing offence's orientation (`A` = its own half, `B` = the half it
  attacked). The dead-ball spot is derived, previewed as the new offence's
  spot, and saved as `payload.deadBall` in the new offence's view.
- An optional end-spot override is entered in the **same throwing-offence
  orientation** and wins over catch+return; it is mirrored on save. The
  current “Ball tot bei (Sicht Gegner)” field is replaced by this override.
- Catch at `B4` + 5 return yards → preview `Nächster Ballbesitz: … ab A9`;
  saved `deadBall: 9`.
- Override `B20` → preview `A20`, saved `deadBall: 20` (this is the case the
  old new-offence-view field got wrong).
- No catch spot and no override → touchback (`A5`), no `payload.deadBall`.
- Pick six → no `payload.deadBall`, touchdown row still written.

### Task 1.1: Rename the result label

**Files:**
- Test: `scorecard_v2/src/components/sheets/PlaySheet.test.tsx`
- Modify: `scorecard_v2/src/components/sheets/PlaySheet.tsx:245-281`

**Step 1: Change the failing expectation**

In `resultRows` tests, replace every `"TD"` with `"Touchdown"`. Also update the
button queries at `PlaySheet.test.tsx:550`, `:964`, `:985`, `:1002`, `:1022`.

```ts
expect(resultRows("pass")[1]).toEqual([
  { value: "touchdown", label: "Touchdown" },
  { value: "safety", label: "Safety" },
  { value: "sack", label: "Sack" },
]);
```

**Step 2: Run it**

```bash
npm --prefix scorecard_v2 run test -- run src/components/sheets/PlaySheet.test.tsx
```

Expected: FAIL — received `"TD"`, expected `"Touchdown"`.

**Step 3: Change the labels**

In `resultRows`, replace `label: "TD"` with `label: "Touchdown"` for pass and
run. Update the doc comment above `resultRows` (it currently says “share the
short TD the scoreboard uses”).

**Step 4: Run it**

```bash
npm --prefix scorecard_v2 run test -- run src/components/sheets/PlaySheet.test.tsx
```

Expected: PASS.

**Step 5: Commit**

```bash
git add scorecard_v2/src/components/sheets/PlaySheet.tsx \
        scorecard_v2/src/components/sheets/PlaySheet.test.tsx
git commit -s -m "fix(scorecard): label the play result Touchdown"
```

### Task 1.2: Derive the interception dead ball in `PlaySheet`

**Files:**
- Test: `scorecard_v2/src/components/sheets/PlaySheet.test.tsx:672-819`
- Modify: `scorecard_v2/src/components/sheets/PlaySheet.tsx:1-20, 451-526, 899-1067`

**Step 1: Replace the old dead-ball tests**

Replace the four tests that type into `Ball tot bei` with these four. Keep the
existing “falls back to the catch spot and the return” test and tighten it.

```ts
it("derives the new offence's spot from catch at B4 and a 5-yard return", async () => {
  const user = userEvent.setup();
  const { onSubmit } = renderSheet({ lastQuarterback: 12 });

  await user.click(screen.getByRole("button", { name: "Interception" }));
  await next(user); // qb → interception
  await user.click(screen.getByRole("button", { name: "B · gegnerische" }));
  await user.type(screen.getByRole("textbox", { name: /Gefangen an/ }), "4");
  await user.type(screen.getByRole("textbox", { name: /Return-Yards/ }), "5");

  expect(screen.getByText(/Nächster Ballbesitz: .* ab A9/)).toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: "Spielzug speichern" }));

  expect(onSubmit).toHaveBeenCalledWith([
    expect.objectContaining({ name: "Pass unvollständig" }),
    expect.objectContaining({
      name: "Interception",
      payload: expect.objectContaining({ deadBall: 9, returnYards: 5 }),
    }),
  ]);
});

it("mirrors a dead-ball override entered in the throwing offence's view", async () => {
  const user = userEvent.setup();
  const { onSubmit } = renderSheet({ lastQuarterback: 12 });

  await user.click(screen.getByRole("button", { name: "Interception" }));
  await next(user);
  // B20 in the throwing offence's orientation is 30 from its own goal; the
  // new offence reads the same dead ball as A20.
  await user.click(
    screen.getByRole("button", { name: "Ball tot: B gegnerische Hälfte" }),
  );
  await user.type(
    screen.getByRole("textbox", { name: /Ball tot bei/ }),
    "20",
  );

  expect(screen.getByText(/Nächster Ballbesitz: .* ab A20/)).toBeInTheDocument();

  await user.click(screen.getByRole("button", { name: "Spielzug speichern" }));

  expect(onSubmit).toHaveBeenCalledWith([
    expect.objectContaining({ name: "Pass unvollständig" }),
    expect.objectContaining({
      name: "Interception",
      payload: expect.objectContaining({ deadBall: 20 }),
    }),
  ]);
});

it("writes a touchback without a catch spot or override", async () => {
  const user = userEvent.setup();
  const { onSubmit } = renderSheet({ lastQuarterback: 12 });

  await user.click(screen.getByRole("button", { name: "Interception" }));
  await next(user);
  await user.click(screen.getByRole("button", { name: "Spielzug speichern" }));

  const [, interception] = (onSubmit.mock.calls[0][0] as unknown[]);
  expect(interception).not.toHaveProperty("payload.deadBall");
});

it("keeps a pick six free of a dead-ball spot", async () => {
  const user = userEvent.setup();
  const { onSubmit } = renderSheet({ lastQuarterback: 12 });

  await user.click(screen.getByRole("button", { name: "Interception" }));
  await next(user);
  await user.click(screen.getByRole("button", { name: "Pick six (Touchdown)" }));
  await user.click(screen.getByRole("button", { name: "Spielzug speichern" }));

  expect(onSubmit).toHaveBeenCalledWith([
    expect.objectContaining({ name: "Pass unvollständig" }),
    expect.objectContaining({
      name: "Interception",
      payload: expect.not.objectContaining({ deadBall: expect.anything() }),
    }),
    expect.objectContaining({ name: "Touchdown" }),
  ]);
});
```

**Step 2: Run it**

```bash
npm --prefix scorecard_v2 run test -- run src/components/sheets/PlaySheet.test.tsx
```

Expected: FAIL — the sheet still treats the override as the new offence's
spot, so `B20` previews `B20` instead of `A20`, and the preview text is
`Ballbesitz ab …`.

**Step 3: Mirror the override, keep catch/return primary**

In `PlaySheet.tsx`:

- Add `mirror` to the `../../app/drive` import.
- Keep `deadBallSide`, `deadBallYards`, `deadBallSpot`, `deadBallInvalid`;
  they are now the **throwing offence's** orientation.
- Replace the derivation:

```ts
const catchSpot = spotFrom(catchSide, catchYards, geometry);
const catchInvalid = catchYards.trim() !== "" && catchSpot === null;
const deadBallSpot = spotFrom(deadBallSide, deadBallYards, geometry);
const deadBallInvalid =
  deadBallYards.trim() !== "" && deadBallSpot === null;
// Catch + return are the pre-turnover inputs. An explicit end spot wins, but
// it is entered in the same orientation and mirrored only on save (R 5-1-1).
const derivedDeadBall = interceptionReturnSpot(
  catchSpot,
  yardsValue(returnYards),
  geometry,
);
const deadBall = pickSix
  ? null
  : deadBallSpot === null
    ? derivedDeadBall
    : mirror(deadBallSpot, geometry);
```

- `stepReady` for `"interception"` becomes
  `!catchInvalid && !deadBallInvalid`.
- In the JSX, keep the catch/return block first. Relabel the override block
  `Ball tot bei (optional, Sicht {teamName})` and keep its A/B + yards input.
  Suggested preview:

```tsx
<p className="sheetnote">
  {deadBall === null
    ? "Ohne Angabe: Touchback, der neue Angriff startet an der eigenen 5."
    : `Nächster Ballbesitz: ${opponentName} ab ${spotText(deadBall, geometry)}.`}
</p>
```

- Keep the pick-six toggle and its note. The `PlaySheet` doc comment
  (“An interception asks for …”) must be updated: catch + return in the
  throwing offence's view, optional end-spot override, mirrored dead ball.

**Step 4: Run it**

```bash
npm --prefix scorecard_v2 run test -- run src/components/sheets/PlaySheet.test.tsx
```

Expected: PASS. Then run the drive tests (they must stay green):

```bash
npm --prefix scorecard_v2 run test -- run src/app/drive.test.ts
```

Expected: PASS, including “starts the new series on the own 9 after a catch at
B4 and a 5-yard return”.

**Step 5: Commit**

```bash
git add scorecard_v2/src/components/sheets/PlaySheet.tsx \
        scorecard_v2/src/components/sheets/PlaySheet.test.tsx
git commit -s -m "fix(scorecard): enter an interception before the field turns"
```

### Task 1.3: The same fix in `SeriesSheet`

**Files:**
- Test: `scorecard_v2/src/components/sheets/SeriesSheet.test.tsx`
- Modify: `scorecard_v2/src/components/sheets/SeriesSheet.tsx:246-321, 514-590`

**Step 1: Write the failing test**

Add:

```ts
it("derives the interception spot from catch and return", async () => {
  const onSubmit = vi.fn(async () => undefined);
  render(
    <SeriesSheet
      mode="interception"
      onClose={vi.fn()}
      onSubmit={onSubmit}
      opponentName="Wolves"
      roster={ROSTER}
      side="home"
      teamName="Ravens"
    />,
  );

  await userEvent.click(screen.getByRole("button", { name: "B · gegnerische" }));
  await userEvent.type(screen.getByRole("textbox", { name: /Gefangen an/ }), "4");
  await userEvent.type(screen.getByRole("textbox", { name: /Return-Yards/ }), "5");

  expect(screen.getByText(/Nächster Ballbesitz: Wolves ab A9/)).toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: "Speichern" }));

  expect(onSubmit).toHaveBeenCalledWith([
    expect.objectContaining({
      name: "Interception",
      payload: expect.objectContaining({ deadBall: 9, returnYards: 5 }),
    }),
  ]);
});
```

**Step 2: Run it**

```bash
npm --prefix scorecard_v2 run test -- run src/components/sheets/SeriesSheet.test.tsx
```

Expected: FAIL — the sheet still has the `deadBallSide`/`deadBallYards` input
and no “Nächster Ballbesitz” preview.

**Step 3: Mirror the override and keep catch/return primary**

In `SeriesSheet.tsx`:

- Keep `deadBallSide`, `deadBallYards`, `deadBallLine`, `deadBallInvalid`,
  `deadBallSpot`; they are now the **throwing offence's** orientation.
- Keep `catchSide`, `catchYards`, `returnYards`.
- Add `mirror` to the `../../app/drive` import and replace `deadBall` with:

```ts
const derivedDeadBall = interceptionReturnSpot(
  catchSpot,
  yardsValue(returnYards),
);
const deadBall = intercepts
  ? deadBallSpot === null
    ? derivedDeadBall
    : mirror(deadBallSpot)
  : null;
const ready = !posting && validation === null && !catchInvalid && !deadBallInvalid;
```

- Keep the override block but relabel it
  `Ball tot bei (optional, Sicht {teamName})`. Keep the catch/return fields
  first and add the preview paragraph (`Nächster Ballbesitz: … ab A9`).
  Update `interceptionEvent`'s doc comment: it already describes the correct
  orientation; the sheet now mirrors the optional override instead of
  treating it as the new offence's spot.

Add one more test for the override:

```ts
it("mirrors a dead-ball override in the series sheet", async () => {
  const onSubmit = vi.fn(async () => undefined);
  render(
    <SeriesSheet
      mode="interception"
      onClose={vi.fn()}
      onSubmit={onSubmit}
      opponentName="Wolves"
      roster={ROSTER}
      side="home"
      teamName="Ravens"
    />,
  );

  await userEvent.click(
    screen.getByRole("button", { name: "Ball tot: B gegnerische Hälfte" }),
  );
  await userEvent.type(
    screen.getByRole("textbox", { name: /Ball tot bei/ }),
    "20",
  );
  expect(screen.getByText(/Nächster Ballbesitz: Wolves ab A20/)).toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: "Speichern" }));

  expect(onSubmit).toHaveBeenCalledWith([
    expect.objectContaining({
      name: "Interception",
      payload: expect.objectContaining({ deadBall: 20 }),
    }),
  ]);
});
```

**Step 4: Run it**

```bash
npm --prefix scorecard_v2 run test -- run src/components/sheets/SeriesSheet.test.tsx
npm --prefix scorecard_v2 run test -- run src/screens/Tracking.test.tsx
```

Expected: PASS. If `Tracking.test.tsx` asserts `Ball tot bei`, update it to
the new labels and the `A9` preview.

**Step 5: Commit**

```bash
git add scorecard_v2/src/components/sheets/SeriesSheet.tsx \
        scorecard_v2/src/components/sheets/SeriesSheet.test.tsx \
        scorecard_v2/src/screens/Tracking.test.tsx
git commit -s -m "fix(scorecard): derive the interception spot in the series sheet"
```

### Task 1.4: Update the in-app help

**Files:**
- Modify: `league_manager/help/content/spieltag-v2.de.md:47, 105-106`

**Step 1: Rewrite the interception sentence**

Replace the “fragt zusätzlich Verteidiger, **Ballbesitz ab** und …” wording
with: the sheet asks for the defender, where the ball was caught and the
return; the app shows where the next series starts; the field turns only with
the next possession. Add `Touchdown` (not `TD`) where the result grid is
described.

**Step 2: Check the help tests**

```bash
pytest league_manager/tests -k help -v
```

Expected: PASS. If a test asserts the old sentence, update it in the same
commit.

**Step 3: Commit**

```bash
git add league_manager/help/content/spieltag-v2.de.md
git commit -s -m "docs(help): describe the interception entry and Touchdown label"
```

**Risk / rollback:** The drive engine is untouched, so a regression can only
come from the sheet's payload. The new tests pin `deadBall: 9`; reverting the
PR restores the old direct field without a data migration.

---

## 5. PR 2 — “Pass unvollständig ändern”: defense an/abwählen

**Branch:** `fix/scorecard-edit-pass-defense`
**Feedback:** item 2
**Depends on:** none
**Size:** S–M
**Files:**

- Modify: `scorecard_v2/src/components/sheets/EditSheet.tsx:83-101, 118-216, 441-514`
- Modify: `scorecard_v2/src/components/sheets/EditSheet.test.tsx`
- Modify: `scorecard_v2/src/screens/tracking-flow/TrackingSheets.tsx:286`
- Modify: `scorecard_v2/src/screens/Tracking.test.tsx` (edit-flow integration)

**Acceptance criteria:**

- Editing a `Pass unvollständig` row shows a defense picker from the
  opponent's roster.
- Selecting a defender writes `payload.defense = {player, deflection: true}`
  and rebuilds `input` as `… · Deflection #11`.
- “Ohne Nummer” removes `payload.defense` and the `Deflection` text.
- Editing a completed pass writes a tackle instead (`payload.defense =
  {player}`, `input` ends `Tackle #11`).
- The offense jersey/QB behavior is unchanged.

### Task 2.1: Teach `editEvent` to replace the defense

**Files:**
- Test: `scorecard_v2/src/components/sheets/EditSheet.test.tsx`
- Modify: `scorecard_v2/src/components/sheets/EditSheet.tsx:118-216`

**Step 1: Write the failing tests**

```ts
it("adds a deflection to an incomplete pass", () => {
  const event = editEvent("Pass unvollständig", {
    payload: { qb: 12, complete: false },
    defender: 11,
  });

  expect(event).toEqual({
    name: "Pass unvollständig",
    input: "QB #12 · Deflection #11",
    payload: {
      qb: 12,
      complete: false,
      yards: 0,
      input: "QB #12 · Deflection #11",
      defense: { player: 11, deflection: true },
    },
  });
});

it("removes the defense again", () => {
  const event = editEvent("Pass unvollständig", {
    payload: { qb: 12, complete: false, defense: { player: 11, deflection: true } },
    defender: null,
  });

  expect(event.payload).not.toHaveProperty("defense");
  expect(event.input).toBe("QB #12");
});

it("writes a tackle for a completed pass", () => {
  const event = editEvent("Pass", {
    payload: { qb: 12, complete: true },
    defender: 11,
    yards: 8,
  });

  expect(event.payload?.defense).toEqual({ player: 11 });
  expect(event.payload?.yards).toBe(8);
  expect(event.input).toBe("8 Yards · QB #12 · Tackle #11");
});
```

**Step 2: Run it**

```bash
npm --prefix scorecard_v2 run test -- run src/components/sheets/EditSheet.test.tsx
```

Expected: FAIL — `defender` is not an accepted option and the defense is kept
from the old payload.

**Step 3: Implement the optional `defender` argument**

In `editEvent`'s options add:

```ts
/** The corrected defender; `undefined` keeps the stored one, `null` clears. */
defender?: number | null;
```

In the `"play"` branch, keep the existing `value`, `signed`, `previous`,
`complete` and `thrower` locals (including the `qb` handling); only replace the
`text`/`nextPayload` part:

```ts
// Existing locals: signed, previous, complete, thrower.
const nextDefender = defender === undefined ? previous.defender : defender;
const deflection =
  nextDefender !== null && event === "Pass unvollständig";
const text = playInput({
  type: playTypeOf(event),
  complete,
  yards: signed,
  qb: thrower,
  defender: nextDefender,
  deflection,
});
const nextPayload: Record<string, unknown> = {
  ...(payload ?? {}),
  yards: signed,
  input: text,
};
if (nextDefender === null) {
  delete nextPayload.defense;
} else {
  nextPayload.defense = deflection
    ? { player: nextDefender, deflection: true }
    : { player: nextDefender };
}
```

The existing `qb` block below this point (`if (playTypeOf(event) === "pass")`)
still runs; do not delete it. That keeps a cleared thrower (`qb: null`) working.

**Step 4: Run it**

```bash
npm --prefix scorecard_v2 run test -- run src/components/sheets/EditSheet.test.tsx
```

Expected: PASS.

**Step 5: Commit**

```bash
git add scorecard_v2/src/components/sheets/EditSheet.tsx \
        scorecard_v2/src/components/sheets/EditSheet.test.tsx
git commit -s -m "fix(scorecard): let a pass correction replace the defense"
```

### Task 2.2: Render the defense picker in `EditSheet`

**Files:**
- Modify: `scorecard_v2/src/components/sheets/EditSheet.tsx:218-350, 441-514`
- Modify: `scorecard_v2/src/screens/tracking-flow/TrackingSheets.tsx:286`
- Test: `scorecard_v2/src/components/sheets/EditSheet.test.tsx`

**Step 1: Write the failing UI test**

```ts
it("shows the opponent's defense on an incomplete pass", async () => {
  const { onSubmit } = renderSheet({
    event: "Pass unvollständig",
    input: "QB #12",
    payload: { qb: 12, complete: false },
  });

  await userEvent.click(screen.getByRole("button", { name: "Defense 11, Wolf" }));
  await userEvent.click(screen.getByRole("button", { name: "Änderung speichern" }));

  expect(onSubmit).toHaveBeenCalledWith(
    expect.objectContaining({
      payload: expect.objectContaining({
        defense: { player: 11, deflection: true },
      }),
    }),
  );
});
```

**Step 2: Run it**

```bash
npm --prefix scorecard_v2 run test -- run src/components/sheets/EditSheet.test.tsx
```

Expected: FAIL — no defense picker is rendered.

**Step 3: Add the picker**

- Add `opponentName?: string` to `EditSheetProps` (default `"Gegner"`).
- In the component:

```ts
const storedDefense = playPayload(payload);
const [defender, setDefender] = useState<number | null>(
  storedDefense.defender,
);
const defenders =
  roster === null
    ? []
    : roster.filter((player) => player.side !== side);
```

- In the `field === "play"` branch, after the QB picker and only for
  `playTypeOf(event) === "pass"`, render:

```tsx
<h3 className="sheetsection">
  {event === "Pass unvollständig"
    ? `Deflection ${opponentName} (optional)`
    : `Tackle ${opponentName} (optional)`}
</h3>
<JerseyPicker
  disabled={posting}
  groupLabel="Trikotnummer Defense"
  label="Defense"
  onChange={setDefender}
  optionalLabel="Ohne Nummer"
  players={defenders}
  value={defender}
/>
```

- Pass `defender` through in `save()`:
  `editEvent(event, { ..., defender })`.
- In `TrackingSheets.tsx`, pass the existing `opponentName` (already in scope
  for the PAT sheet) into `<EditSheet … opponentName={opponentName} />`.

**Step 4: Run it**

```bash
npm --prefix scorecard_v2 run test -- run src/components/sheets/EditSheet.test.tsx
npm --prefix scorecard_v2 run test -- run src/screens/Tracking.test.tsx
```

Expected: PASS. Add one Tracking integration assertion only if the existing
edit-flow test does not already cover the `EditSheet` props.

**Step 5: Commit**

```bash
git add scorecard_v2/src/components/sheets/EditSheet.tsx \
        scorecard_v2/src/components/sheets/EditSheet.test.tsx \
        scorecard_v2/src/screens/tracking-flow/TrackingSheets.tsx
git commit -s -m "fix(scorecard): show the defense picker when editing a pass"
```

**Risk / rollback:** The correction path writes a new event and undoes the old
one, so a malformed `payload.defense` would corrupt that row's text. The
three `editEvent` tests are the guard; no migration.

---

## 6. PR 3 — Penalty search understands abbreviations

**Branch:** `feat/scorecard-penalty-aliases`
**Feedback:** item 4
**Depends on:** none
**Size:** S
**Files:**

- Modify: `gameevents/sport/flag_football_5v5.json:67-142` (both illegal
  contact rows)
- Modify: `scorecard_v2/src/components/sheets/PenaltySheet.tsx:37-69`
- Modify: `scorecard_v2/src/components/sheets/PenaltySheet.test.tsx`
- Test: `gameevents/tests/test_rules_definition.py`

**Acceptance criteria:**

- `IKD`, `ikd`, `IlKonDe` and `il kon de` all find **illegaler Kontakt
  Defense**.
- `IKO`, `iko` and `il kon of` find **illegaler Kontakt Offense**.
- Existing name/short/English/code/alias searches keep working.
- The penalty definition remains the only place the aliases live.

### Task 3.1: Add the aliases to the definition

**Files:**
- Modify: `gameevents/sport/flag_football_5v5.json`
- Test: `gameevents/tests/test_rules_definition.py`

**Step 1: Write the failing backend test**

```python
def test_illegal_contact_aliases_cover_the_officials_short_forms():
    rules = load_rules()
    by_code = {row["code"]: row for row in rules["penalties"]}

    assert "IKD" in by_code["illegaler_kontakt_defense"]["aliases"]
    assert "IlKonDe" in by_code["illegaler_kontakt_defense"]["aliases"]
    assert "IKO" in by_code["illegaler_kontakt_offense"]["aliases"]
```

**Step 2: Run it**

```bash
pytest gameevents/tests/test_rules_definition.py -v
```

Expected: FAIL — `KeyError`/missing alias.

**Step 3: Add the aliases**

For `illegaler_kontakt_defense`:

```json
"aliases": ["Holding", "DH", "IKD", "IlKonDe", "il kon de"]
```

For `illegaler_kontakt_offense`:

```json
"aliases": ["Holding", "OH", "IKO", "IlKonOf", "il kon of"]
```

Keep the existing `short` (`IC`) and `name_en`; do not remove `Holding`/`DH`/`OH`
even though they are ambiguous — the sheet lists all matches.

**Step 4: Run it**

```bash
pytest gameevents/tests/test_rules_definition.py -v
```

Expected: PASS.

**Step 5: Commit**

```bash
git add gameevents/sport/flag_football_5v5.json \
        gameevents/tests/test_rules_definition.py
git commit -s -m "feat(scorecard): add illegal-contact search aliases"
```

### Task 3.2: Normalise the frontend search

**Files:**
- Modify: `scorecard_v2/src/components/sheets/PenaltySheet.tsx:37-69`
- Test: `scorecard_v2/src/components/sheets/PenaltySheet.test.tsx`

**Step 1: Write the failing test**

`PenaltySheet.test.tsx` already has a generated `PENALTIES` fixture (50 rows)
but no illegal-contact entries or aliases. Build a small fixture from the real
catalogue rows instead of inventing `CATALOGUE`:

```ts
const ILLEGAL_CONTACT: Penalty[] = [
  {
    code: "illegaler_kontakt_defense",
    name: "illegaler Kontakt Defense",
    short: "IC",
    name_en: "Illegal Contact (Defense)",
    aliases: ["Holding", "DH", "IKD", "IlKonDe", "il kon de"],
    subtext: "BS/1st 10",
    isPenaltyAgainstOpponent: true,
  },
  {
    code: "illegaler_kontakt_offense",
    name: "illegaler Kontakt Offense",
    short: "IC",
    name_en: "Illegal Contact (Offense)",
    aliases: ["Holding", "OH", "IKO", "IlKonOf", "il kon of"],
    subtext: "BS/LoD 10",
    isPenaltyAgainstOpponent: false,
  },
];

it.each([
  ["IKD", "illegaler Kontakt Defense", "illegaler Kontakt Offense"],
  ["ikd", "illegaler Kontakt Defense", "illegaler Kontakt Offense"],
  ["IlKonDe", "illegaler Kontakt Defense", "illegaler Kontakt Offense"],
  ["il kon de", "illegaler Kontakt Defense", "illegaler Kontakt Offense"],
  ["IKO", "illegaler Kontakt Offense", "illegaler Kontakt Defense"],
  ["il kon of", "illegaler Kontakt Offense", "illegaler Kontakt Defense"],
])("finds %s", (query, expected, other) => {
  const names = filterPenalties(ILLEGAL_CONTACT, query).map(
    (penalty) => penalty.name,
  );
  expect(names).toContain(expected);
  expect(names).not.toContain(other);
});
```

**Step 2: Run it**

```bash
npm --prefix scorecard_v2 run test -- run src/components/sheets/PenaltySheet.test.tsx
```

Expected: FAIL for the acronym/spaced cases (substring match misses them).

**Step 3: Normalise both sides**

```ts
function normalised(value: string): string {
  return value
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]/g, "");
}

export function filterPenalties(
  penalties: Penalty[],
  search: string,
): Penalty[] {
  const needle = normalised(search);
  if (needle === "") {
    return penalties;
  }
  return penalties.filter((penalty) => {
    const haystack = [
      penalty.name,
      penalty.short,
      penalty.name_en,
      penalty.code,
      ...(penalty.aliases ?? []),
    ]
      .filter((value): value is string => typeof value === "string")
      .map(normalised)
      .join(" ");
    return haystack.includes(needle);
  });
}
```

Keep the doc comment; add a sentence that the comparison ignores case,
diacritics, spaces and punctuation, so `il kon de` equals `ilkonde`.

**Step 4: Run it**

```bash
npm --prefix scorecard_v2 run test -- run src/components/sheets/PenaltySheet.test.tsx
```

Expected: PASS. Also run the full sheet suite to catch an ordering change:

```bash
npm --prefix scorecard_v2 run test -- run src/components/sheets
```

Expected: PASS. `orderPenalties` is unchanged; only the filter changes.

**Step 5: Commit**

```bash
git add scorecard_v2/src/components/sheets/PenaltySheet.tsx \
        scorecard_v2/src/components/sheets/PenaltySheet.test.tsx
git commit -s -m "feat(scorecard): match penalty abbreviations and spaced codes"
```

**Risk / rollback:** Normalisation is broader than substring: `"12"` still
matches only strings containing `12`; no empty-needle short circuit is lost.
The JSON change is additive. Reverting both files restores the old behaviour.

---

## 7. PR 4 — Challenge text: 250 characters, enforced end to end

**Branch:** `fix/scorecard-challenge-limit`
**Feedback:** item 5
**Depends on:** none
**Size:** M
**Files:**

- Create: `gameevents/constants.py` (or add to an existing constants module if
  one exists)
- Modify: `gamedays/models.py:342`
- Create: `gamedays/migrations/00xx_alter_teamlog_input.py` (generated)
- Modify: `gameevents/api/serializers.py`
- Modify: `gamedays/api/write_guards.py`
- Create: `scorecard_v2/src/app/limits.ts` (`MAX_CHALLENGE_TEXT`)
- Modify: `scorecard_v2/src/components/sheets/ChallengeSheet.tsx`
- Modify: `scorecard_v2/src/components/sheets/ChallengeSheet.test.tsx`
- Modify: `scorecard_v2/src/components/sheets/EditSheet.tsx` (text field)
- Modify: `scorecard_v2/src/components/sheets/EditSheet.test.tsx` (only if a
  text-limit assertion is added)
- Test: `gameevents/tests/api/test_challenge_length.py` (new)

**Acceptance criteria:**

- The challenge input stops at 250 characters, including paste.
- A 250-character challenge saves and appears in the log.
- 251 characters are rejected with HTTP 400 at both API entry points, never a
  database error.
- Old stored challenges longer than 250 still replay (no replay-time
  rejection).
- The edit sheet's challenge text field has the same limit.

### Task 4.1: Widen the storage and pin the limit

**Files:**
- Modify: `gamedays/models.py`
- Create: `gamedays/migrations/00xx_alter_teamlog_input.py`
- Create: `gameevents/constants.py`

**Step 1: Write the failing model/API test**

Create `gameevents/tests/api/test_challenge_length.py` with the helpers that
already exist in `gameevents/tests/api/support.py` (`make_game`, `login`,
`post_events`). Do not invent a second fixture style.

```python
import pytest

from gameevents.tests.api.support import (
    legacy_body,
    login,
    make_game,
    post_events,
    post_legacy,
)
from gamedays.models import TeamLog


def challenge_body(text):
    return {
        "events": [
            {"type": "challenge", "side": "home", "payload": {"text": text}}
        ]
    }


def test_teamlog_input_is_wide_enough_for_250_characters():
    # Deterministic on SQLite too: SQLite does not enforce varchar length,
    # so the model field -- not a failed insert -- is the RED here.
    assert TeamLog._meta.get_field("input").max_length >= 250


def test_non_string_challenge_text_is_not_length_checked():
    # The projector ignores a non-string text; the validator must not crash.
    from gameevents.api.serializers import _challenge_text

    assert _challenge_text({"payload": {"text": 123}}) is None
    assert _challenge_text({"payload": {"input": None}}) is None


@pytest.mark.django_db
def test_a_250_character_challenge_is_stored(client):
    game, _, _ = make_game("challenge-250")
    login(client)

    response = post_events(client, game, challenge_body("x" * 250))

    assert response.status_code == 201
    row = TeamLog.objects.filter(gameinfo=game, event="Challenge").latest("pk")
    assert len(row.input) == 250


@pytest.mark.django_db
def test_a_251_character_challenge_is_rejected(client):
    game, _, _ = make_game("challenge-251")
    login(client)

    response = post_events(client, game, challenge_body("x" * 251))

    assert response.status_code == 400


@pytest.mark.django_db
def test_the_legacy_challenge_entry_has_the_same_limit(client):
    game, home, _ = make_game("challenge-legacy")
    login(client)

    ok = post_legacy(
        client,
        game,
        legacy_body(game, home, [{"name": "Challenge", "input": "x" * 250}]),
    )
    too_long = post_legacy(
        client,
        game,
        legacy_body(game, home, [{"name": "Challenge", "input": "x" * 251}]),
    )

    assert ok.status_code == 201
    assert too_long.status_code == 400
```

If the projector needs a period/start for a plain challenge, add the same
start event the existing API write tests use. The 251 cases are the
deterministic validator RED; the 250 storage case only bites on MariaDB until
the model is widened. Challenge projection tests live in
`gameevents/tests/test_projector.py:594-620`; there is no challenge case in
`test_append.py` yet, so this module is the right place.

**Step 2: Run it**

```bash
pytest gameevents/tests/api/test_challenge_length.py -v
```

Expected: FAIL — the model field is `max_length=100` (the deterministic RED),
and the 251/legacy cases are accepted because no validator exists yet. The
250-storage case also fails on MariaDB, but may pass on SQLite because SQLite
does not enforce `varchar` length.

**Step 3: Add the constant and widen the column**

`gameevents/constants.py`:

```python
#: Longest challenge reason the scorecard accepts. The row stores it in
#: ``TeamLog.input``; the model is wider so a future limit change is not a
#: second migration.
MAX_CHALLENGE_TEXT = 250
```

`gamedays/models.py:342`:

```python
input = models.CharField(max_length=500, default="", null=True)
```

Generate the migration:

```bash
python manage.py makemigrations gamedays --name widen_teamlog_input
```

Inspect it: it must only alter `TeamLog.input`. Do not add data migrations.

**Step 4: Validate both request shapes**

In `gameevents/api/serializers.py`:

```python
from gameevents.constants import MAX_CHALLENGE_TEXT

def _challenge_text(event) -> str | None:
    payload = event.get("payload") or {}
    text = payload.get("text") or payload.get("input")
    return text if isinstance(text, str) else None

def _validate_challenge_lengths(events):
    for event in events:
        if event.get("type") != "challenge":
            continue
        text = _challenge_text(event)
        if text is not None and len(text) > MAX_CHALLENGE_TEXT:
            raise ValidationError({
                "events": f"a challenge text may be at most {MAX_CHALLENGE_TEXT} characters"
            })
```

Call `_validate_challenge_lengths(events)` after
`serializer.is_valid(raise_exception=True)` in the envelope branch.

In `gamedays/api/write_guards.py`, import the constant at the top
(`from gameevents.constants import MAX_CHALLENGE_TEXT`) and add to the legacy
entry loop:

```python
if name == "Challenge":
    text = entry.get("input")
    if isinstance(text, str) and len(text) > MAX_CHALLENGE_TEXT:
        raise ValidationError({
            "event": f"a challenge text may be at most {MAX_CHALLENGE_TEXT} characters"
        })
```

**Step 5: Run it**

```bash
pytest gameevents/tests/api/test_challenge_length.py -v
pytest gameevents/tests/api/test_append.py -v
```

Expected: PASS. The 251 case is a 400, the 250 case stores 250 characters.

**Step 6: Commit**

```bash
git add gameevents/constants.py gamedays/models.py \
        gamedays/migrations/00xx_alter_teamlog_input.py \
        gameevents/api/serializers.py gamedays/api/write_guards.py \
        gameevents/tests/api/test_challenge_length.py
git commit -s -m "fix(scorecard): accept 250-character challenge texts"
```

### Task 4.2: Stop the input at 250

**Files:**
- Modify: `scorecard_v2/src/components/sheets/ChallengeSheet.tsx:35-96`
- Test: `scorecard_v2/src/components/sheets/ChallengeSheet.test.tsx`
- Modify: `scorecard_v2/src/components/sheets/EditSheet.tsx:424-439`

**Step 1: Write the failing UI test**

```ts
it("stops at 250 characters and saves the 250", async () => {
  const onSubmit = vi.fn(async () => undefined);
  renderSheet({ onSubmit });

  const input = screen.getByRole("textbox", { name: /Was wird gechallenget/ });
  await userEvent.type(input, "x".repeat(260));

  expect(input).toHaveValue("x".repeat(250));
  expect(screen.getByText("250/250")).toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: "Challenge speichern" }));
  expect(onSubmit).toHaveBeenCalledWith({
    name: "Challenge",
    input: "x".repeat(250),
  });
});
```

**Step 2: Run it**

```bash
npm --prefix scorecard_v2 run test -- run src/components/sheets/ChallengeSheet.test.tsx
```

Expected: FAIL — the input accepts 260 characters and there is no counter.

**Step 3: Enforce the limit in the component**

Import `MAX_CHALLENGE_TEXT` from one shared frontend constant,
`scorecard_v2/src/app/limits.ts` (create it):

```ts
/** Longest challenge reason the API accepts. Keep in sync with
 * gameevents/constants.py::MAX_CHALLENGE_TEXT. */
export const MAX_CHALLENGE_TEXT = 250;
```

Use it in both `ChallengeSheet.tsx` and `EditSheet.tsx`. Then:

```tsx
<input
  // ...
  maxLength={MAX_CHALLENGE_TEXT}
  onChange={(event) =>
    setText(event.target.value.slice(0, MAX_CHALLENGE_TEXT))
  }
  value={text}
/>
<p className="sheetnote">
  {text.length}/{MAX_CHALLENGE_TEXT}
</p>
```

Also make `challengeEvent` defensive (programmatic callers):

```ts
const trimmed = text.trim().slice(0, MAX_CHALLENGE_TEXT);
```

The two constants (backend and frontend) are intentionally separate: the
frontend must work offline, and an equality test would need generated types.

In `EditSheet.tsx`, apply the limit only to the Challenge text, not to
Turnover:
`maxLength={event === "Challenge" ? MAX_CHALLENGE_TEXT : undefined}`. Turnover
keeps its current behavior; only the challenge has a stated 250 limit.

**Step 4: Run it**

```bash
npm --prefix scorecard_v2 run test -- run src/components/sheets/ChallengeSheet.test.tsx
npm --prefix scorecard_v2 run test -- run src/components/sheets/EditSheet.test.tsx
```

Expected: PASS.

**Step 5: Commit**

```bash
git add scorecard_v2/src/components/sheets/ChallengeSheet.tsx \
        scorecard_v2/src/components/sheets/ChallengeSheet.test.tsx \
        scorecard_v2/src/components/sheets/EditSheet.tsx \
        scorecard_v2/src/components/sheets/EditSheet.test.tsx
git commit -s -m "fix(scorecard): cap the challenge text at 250 characters"
```

**Risk / rollback:** The migration is additive (widen only). Old >250 rows
replay because the API validates new writes only; if a projector guard is ever
added, it must not reject historical payloads. Reverting the PR requires a
reverse migration that would fail on any 250-character row — keep the
migration until the data is cleaned if a rollback is ever considered.

---

## 8. PR 5 — Mobile sheets: keyboard offset and scrollable body

**Branch:** `fix/scorecard-mobile-sheets`
**Feedback:** items 6 and 7
**Depends on:** none
**Size:** M
**Files:**

- Modify: `scorecard_v2/src/components/sheets/Sheet.tsx:93-132`
- Modify: `scorecard_v2/src/styles/app.css:2582-2700`
- Modify: `scorecard_v2/src/components/sheets/Sheet.test.tsx`
- Device verification on stage (iPhone Safari, Android Chrome)

**Working hypothesis:** both reports are the same layout bug. `.sheet` sizes
against `92dvh` (the layout viewport), while a focused input opens the software
keyboard and shrinks the **visual** viewport. The sheet stays behind the
keyboard; its `.sheetbody` scroller is partly or wholly outside the visible
area, which is why a drag only “works” from the header. The fix is one
visual-viewport offset for every sheet, plus a real `pan-y` scroll surface.

**Acceptance criteria:**

- Tapping the Spielzeit minutes field keeps the sheet and the field above the
  keyboard on iOS Safari and Android Chrome.
- The sheet never extends below `visualViewport.height + offsetTop`.
- The Auszeit popup scrolls when the drag starts on any body content, not only
  on the header.
- Desktop/tablet dialogs are unchanged.
- No `100dvh`-only regression in the large-desktop zoom path (`--ui-scale`).

### Task 5.1: Track the visual viewport in `Sheet`

**Files:**
- Test: `scorecard_v2/src/components/sheets/Sheet.test.tsx`
- Modify: `scorecard_v2/src/components/sheets/Sheet.tsx`

**Step 1: Write the failing test**

```ts
it("tracks the visual viewport so the sheet stays above the keyboard", () => {
  const listeners = new Set<() => void>();
  const viewport = {
    height: 420,
    offsetTop: 0,
    addEventListener: (_: string, cb: () => void) => listeners.add(cb),
    removeEventListener: (_: string, cb: () => void) => listeners.delete(cb),
  };
  Object.defineProperty(window, "visualViewport", {
    configurable: true,
    value: viewport,
  });

  render(
    <Sheet onClose={vi.fn()} title="Spielzeit">
      <input aria-label="Minuten" />
    </Sheet>,
  );

  const sheet = screen.getByRole("dialog");
  expect(sheet.style.getPropertyValue("--sheet-vv-height")).toBe("420px");

  viewport.height = 300;
  act(() => listeners.forEach((cb) => cb()));
  expect(sheet.style.getPropertyValue("--sheet-vv-height")).toBe("300px");
});
```

Add a second test that `window.visualViewport` being undefined does not throw
(jsdom default / older browsers). Add a third test for the `node === null`
path: unmount the sheet, then invoke the captured resize listener; it must not
throw (this covers the branch-gate finding for PR 5).

**Step 2: Run it**

```bash
npm --prefix scorecard_v2 run test -- run src/components/sheets/Sheet.test.tsx
```

Expected: FAIL — the CSS variables are never set.

**Step 3: Set the variables from `visualViewport`**

In `Sheet.tsx`, inside the existing mount effect (or its own effect):

```ts
useEffect(() => {
  const viewport = globalThis.visualViewport;
  if (viewport === undefined) {
    return;
  }
  const sync = (): void => {
    const node = sheet.current;
    if (node === null) {
      return;
    }
    const bottom = Math.max(
      0,
      globalThis.innerHeight - (viewport.height + viewport.offsetTop),
    );
    node.style.setProperty("--sheet-vv-height", `${viewport.height}px`);
    node.style.setProperty("--sheet-vv-bottom", `${bottom}px`);
  };
  sync();
  viewport.addEventListener("resize", sync);
  viewport.addEventListener("scroll", sync);
  return () => {
    viewport.removeEventListener("resize", sync);
    viewport.removeEventListener("scroll", sync);
  };
}, []);
```

`innerHeight` is the layout viewport height; the difference to
`visualViewport.height + offsetTop` is the keyboard (and the browser chrome on
iOS).

**Step 4: Run it**

```bash
npm --prefix scorecard_v2 run test -- run src/components/sheets/Sheet.test.tsx
```

Expected: PASS.

**Step 5: Commit**

```bash
git add scorecard_v2/src/components/sheets/Sheet.tsx \
        scorecard_v2/src/components/sheets/Sheet.test.tsx
git commit -s -m "fix(scorecard): keep sheets above the visual viewport"
```

### Task 5.2: Size and scroll the sheet from those variables

**Files:**
- Modify: `scorecard_v2/src/styles/app.css:2594-2700`

**Step 1: Update `.sheet`**

```css
.sheet {
  /* ... existing ... */
  max-height: min(
    calc(92dvh / var(--ui-scale)),
    calc(var(--sheet-vv-height, 100dvh) / var(--ui-scale) - var(--space-4))
  );
  margin-bottom: calc(var(--sheet-vv-bottom, 0px) / var(--ui-scale));
}
```

Keep the `@media (min-width: 900px)` override (`86dvh`, centred dialog); it
should not use the phone offset. If the tablet keyboard also needs it, apply
the same variables there as a follow-up, not in this PR.

**Step 2: Make the body a real touch scroller**

```css
.sheetbody {
  /* ... existing ... */
  touch-action: pan-y;
}
```

Do **not** remove `overscroll-behavior: contain`; it keeps the page behind the
sheet still. The `.sheet` keeps `overflow: hidden`, so the body remains the
only scroller.

**Step 3: Run the frontend checks**

```bash
npm --prefix scorecard_v2 run test:run
npm --prefix scorecard_v2 run eslint
npm --prefix scorecard_v2 run build
```

Expected: PASS.

**Step 4: Device verification on stage**

Deploy the branch to stage (`./container/deploy.sh stage`) and check on a real
phone:

1. Open a game, tap **Spielzeit**: the minutes field and the sheet footer are
   visible above the keyboard.
2. Open **Auszeit**: drag from the history text, the clock fields and the
   footer; all scroll.
3. Rotate to landscape and back; the sheet re-fits.
4. On a desktop, open **Strafe**: the 960px two-column dialog is unchanged.

Record the device/OS in the PR description. Screenshots are optional; the
manual checklist is required.

**Step 5: Commit**

```bash
git add scorecard_v2/src/styles/app.css
git commit -s -m "fix(scorecard): size mobile sheets against the visual viewport"
```

**Risk / rollback:** `visualViewport` is widely supported; the fallback keeps
`100dvh` when it is missing. A bad offset only shifts the sheet, never the
data. Revert the CSS and the effect together.

---

## 9. PR 6 — Leave guard for browser back and swipe-back

**Branch:** `fix/scorecard-leave-guard`
**Feedback:** item 8
**Depends on:** none
**Size:** S–M
**Files:**

- Create: `scorecard_v2/src/app/leaveGuard.ts`
- Create: `scorecard_v2/src/app/leaveGuard.test.ts`
- Modify: `scorecard_v2/src/App.tsx:179-188, 261-336, 410-430` (the URL effect must run before the guard effect)
- Modify: `scorecard_v2/src/App.test.tsx` (wiring + sentinel count)
- Keep green: `scorecard_v2/src/app/flow.failures.test.tsx:523-534`
  (#2204: no `beforeunload`)

**Acceptance criteria:**

- While a game is open (setup, tracking, finalize), a browser back or a mobile
  swipe-back asks for confirmation before leaving.
- Cancel keeps the official on the game, with the game URL restored.
- Confirm leaves the page (the browser's own back target).
- The guard is installed **once per game**, not on every setup→tracking→
  finalize transition; cleanup pops its own sentinel.
- `beforeunload` is **not** added. `flow.failures.test.tsx:523-534` keeps
  asserting `defaultPrevented === false` (#2204).
- The gameday list and the result screen are not guarded.
- The in-app **Zurück** button is unchanged (it is not a history navigation).

### Task 6.1: The guard module

**Files:**
- Create: `scorecard_v2/src/app/leaveGuard.ts`
- Create: `scorecard_v2/src/app/leaveGuard.test.ts`

**Step 1: Write the failing test**

```ts
import { afterEach, describe, expect, it, vi } from "vitest";

import { installLeaveGuard } from "./leaveGuard";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("installLeaveGuard", () => {
  it("asks before a popstate and restores the URL on cancel", () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    const push = vi.spyOn(window.history, "pushState");
    const cleanup = installLeaveGuard(true, "Spiel verlassen?");

    window.dispatchEvent(new PopStateEvent("popstate"));

    expect(confirm).toHaveBeenCalledWith("Spiel verlassen?");
    expect(push).toHaveBeenCalledTimes(2); // mount sentinel + cancel
    cleanup();
  });

  it("leaves when the official confirms", () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const back = vi.spyOn(window.history, "back").mockImplementation(() => {});
    const cleanup = installLeaveGuard(true, "Spiel verlassen?");

    window.dispatchEvent(new PopStateEvent("popstate"));

    expect(back).toHaveBeenCalledTimes(1);
    cleanup();
  });

  it("does not prompt twice after a confirm", () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
    vi.spyOn(window.history, "back").mockImplementation(() => {});
    const cleanup = installLeaveGuard(true, "Spiel verlassen?");

    window.dispatchEvent(new PopStateEvent("popstate"));
    window.dispatchEvent(new PopStateEvent("popstate"));

    expect(confirm).toHaveBeenCalledTimes(1);
    cleanup();
  });

  it("pops its sentinel on cleanup", () => {
    vi.spyOn(window.history, "pushState");
    const back = vi.spyOn(window.history, "back").mockImplementation(() => {});
    const cleanup = installLeaveGuard(true, "Spiel verlassen?");

    cleanup();

    expect(back).toHaveBeenCalledTimes(1);
  });

  it("does nothing while inactive", () => {
    const confirm = vi.spyOn(window, "confirm");
    const cleanup = installLeaveGuard(false, "Spiel verlassen?");

    window.dispatchEvent(new PopStateEvent("popstate"));

    expect(confirm).not.toHaveBeenCalled();
    cleanup();
  });

  it("keeps #2204: no beforeunload prompt", () => {
    const cleanup = installLeaveGuard(true, "Spiel verlassen?");
    const event = new Event("beforeunload", { cancelable: true });

    window.dispatchEvent(event);

    expect(event.defaultPrevented).toBe(false);
    cleanup();
  });
});
```

**Step 2: Run it**

```bash
npm --prefix scorecard_v2 run test -- run src/app/leaveGuard.test.ts
```

Expected: FAIL — the module does not exist.

**Step 3: Implement the guard**

```ts
/**
 * Ask before browser back / swipe-back leaves an open game.
 *
 * The app is a single page and rewrites its URL with `replaceState`, so it
 * owns no history stack. A sentinel entry is pushed once per game: the first
 * back lands on the previous entry and fires `popstate`, where the official
 * can cancel (push a fresh sentinel at the *current* URL) or confirm (go back
 * once more to the real target). Cleanup pops the sentinel so setup→tracking
 * →finalize cannot stack them. No `beforeunload`: #2204 removed the leave-site
 * prompt because every write is already in the outbox.
 */
export function installLeaveGuard(
  active: boolean,
  message: string,
): () => void {
  if (!active) {
    return () => {};
  }

  const pushSentinel = (): void => {
    globalThis.history.pushState(
      { scorecardGuard: true },
      "",
      globalThis.location.href,
    );
  };
  pushSentinel();

  let leaving = false;
  const detach = (): void => {
    globalThis.removeEventListener("popstate", onPopState);
  };
  const onPopState = (): void => {
    if (leaving) {
      return;
    }
    if (globalThis.confirm(message)) {
      leaving = true;
      // The popstate already left the sentinel; do not pop again here.
      detach();
      globalThis.history.back();
      return;
    }
    pushSentinel();
  };

  globalThis.addEventListener("popstate", onPopState);

  function cleanup(): void {
    detach();
    if (!leaving && globalThis.history.state?.scorecardGuard === true) {
      // Pop our own sentinel; the listener is gone, so this is silent.
      globalThis.history.back();
    }
  }

  return cleanup;
}
```

**Step 4: Run it**

```bash
npm --prefix scorecard_v2 run test -- run src/app/leaveGuard.test.ts
```

Expected: PASS.

**Step 5: Commit**

```bash
git add scorecard_v2/src/app/leaveGuard.ts \
        scorecard_v2/src/app/leaveGuard.test.ts
git commit -s -m "feat(scorecard): guard leaving an open game"
```

### Task 6.2: Wire it in `App`

**Files:**
- Modify: `scorecard_v2/src/App.tsx`
- Test: `scorecard_v2/src/App.test.tsx`

**Step 1: Write the failing tests**

At the `App` level, render a game, spy on `window.confirm`, dispatch
`popstate`, and assert the message. Add a sentinel-count assertion:

```ts
it("installs one leave guard per game, not per phase", async () => {
  const push = vi.spyOn(window.history, "pushState");
  // open setup → tracking → finalize with the existing helpers
  // ...
  expect(push).toHaveBeenCalledTimes(1);
});
```

Also keep `flow.failures.test.tsx:523-534` in the run; it asserts that
`beforeunload` is **not** prevented. Add a URL-after-cleanup test:

```ts
it("keeps the game URL after the guard is cleaned up", async () => {
  // open a game (setup → tracking → finalize) with the existing helpers
  // ...
  expect(globalThis.location.pathname).toContain("/game/");
});
```

**Step 2: Run it**

```bash
npm --prefix scorecard_v2 run test -- run src/App.test.tsx
npm --prefix scorecard_v2 run test -- run src/app/flow.failures.test.tsx
```

Expected: FAIL for the new wiring; the #2204 test passes.

**Step 3: Add the effect and preserve history state**

`rewriteUrl` currently calls `history.replaceState(null, "", url)`, which
erases the sentinel marker on every in-app screen change. Preserve the state:

```ts
globalThis.history.replaceState(
  globalThis.history.state,
  "",
  url.toString(),
);
```

Then, inside `Flow()`, **after** the URL-sync effect (`App.tsx:410-430`) so
the game URL is already in place before the sentinel is pushed:

```ts
import { installLeaveGuard } from "./app/leaveGuard";

const guardActive =
  state.game !== null &&
  (state.phase === "setup" ||
    state.phase === "tracking" ||
    state.phase === "finalize");

useEffect(
  () =>
    installLeaveGuard(
      guardActive,
      "Spiel verlassen? Du musst dich danach neu anmelden.",
    ),
  [state.game?.id, guardActive],
);
```

`guardActive` stays `true` across setup→tracking→finalize, so the dependency
does not change and the sentinel is not re-pushed. It changes only when the
game opens or closes. Effect order matters: if the guard effect ran before the
URL effect, the sentinel would be pushed on the list URL and cleanup would pop
back to the list while the game/result screen is still mounted. Do not guard
`result` or the lists. Do not intercept the `Screen` back button; `handleBack`
stays as it is.

**Step 4: Run it**

```bash
npm --prefix scorecard_v2 run test -- run src/App.test.tsx
npm --prefix scorecard_v2 run test -- run src/app/flow.failures.test.tsx
npm --prefix scorecard_v2 run test:run
```

Expected: PASS, including the #2204 test.

**Step 5: Commit**

```bash
git add scorecard_v2/src/App.tsx scorecard_v2/src/App.test.tsx
git commit -s -m "feat(scorecard): confirm before leaving an open game"
```

**Device check:** on stage, open a game, swipe back → dialog; cancel → same
game; confirm → leaves; in-app **Zurück** does not prompt; reload does **not**
prompt (#2204). Record the browser/OS in the PR.

**Risk / rollback:** A history trap can be hostile. Keep it scoped to an open
game, install once per game, and always provide a way out (confirm). If a
browser double-fires `popstate`, the `leaving` flag prevents a second prompt.
Cleanup pops exactly its own sentinel. Reverting App.tsx restores the old
behaviour; the module is unused.

---

## 10. PR 7 — Backend: exact score endpoint with half semantics

**Branch:** `feat/scorecard-score-endpoint`
**Feedback:** item 9a
**Depends on:** none (PR 8 stacks on it)
**Size:** M
**Files:**

- Create: `gamedays/service/score_service.py`
- Create: `gamedays/tests/test_score_service.py`
- Create: `gamedays/api/tests/test_game_score_api.py`
- Create: `gamedays/conftest.py` (shared `v2_game` fixture)
- Modify: `gamedays/constants.py` (add `API_GAME_SCORE`)
- Modify: `gamedays/api/urls.py`
- Modify: `gamedays/api/game_views.py` (new `GameScoreAPIView`)
- Modify: `gamedays/api/views.py` (use the shared half rule in the staff result edit)
- Reuse: `gameevents/service/result.py::record_result_correction`

**Contract (proposed):**

```http
PUT /api/game/<id>/score
Content-Type: application/json

{"half": 1, "home": 10, "away": 20}
```

`half` is the half the official is entering. `home`/`away` are the **current
cumulative** score at that point, exactly as the feedback describes.

- `half: 1` sets `fh`; the stored `sh` is left alone.
- `half: 2` keeps `fh` and sets `sh = entered - fh`; without a prior first-half
  entry, `fh` counts as `0` (so a lone `20:30` means `0:0` + `20:30`).
- `Gameresult.fh`/`.sh` are nullable (`gamedays/models.py:243-244`); read them
  as `fh or 0` / `sh or 0` before `split_score`.
- A second-half value below the stored first-half value is rejected (`400`);
  the official must correct the first half first.
- The game status is not changed by this endpoint. Finishing remains
  `POST /api/game/<id>/finalize`.
- A finished game (`finished_game_response`) is refused with its existing
  `409`/response, like the other write endpoints.
- The endpoint uses the same device lock as possession
  (`device_lock_response`), so a second phone gets the existing `409`.
- After writing `Gameresult`, call `record_result_correction(game,
  author=request.user)` so the v2 projection (ticker/feed) shows the same
  score. No `TeamLog` row is written (D5).
- Mirror the result to the designer canvas node with
  `designer_hooks.sync_canvas_node_scores(game, halftime, final)`.
- The write runs in `transaction.atomic()` and rolls back on a
  `ScoreInputError`, `NegativeResult` or `InvalidEnvelope` (the same pattern as
  `GameResultUpdateAPIView`).

**Acceptance criteria:**

- The three examples from the feedback pass:
  - `10:20` in H1, then `20:30` in H2 → `fh 10:20`, `sh 10:10`, total `20:30`.
  - Only `20:30` in H2 → `fh 0:0`, `sh 20:30`, total `20:30`.
  - A correction downwards in H2 → the second-half delta shrinks, total follows.
- Negative, non-integer, `half` outside `1|2`, and a second-half value below
  `fh` return `400` with a stable message.
- The staff result edit (`GameResultUpdateAPIView`) uses the same rule and now
  also returns `400` for a final below the first half (intentional behavior
  change; see Task 7.4).
- A device-lock conflict returns the existing `409` body.
- A v2-owned game gets a `correction/result`; a legacy game only updates
  `Gameresult`.
- Every DB-touching test asserts its query count.

### Task 7.1: The pure half arithmetic

**Files:**
- Create: `gamedays/service/score_service.py`
- Create: `gamedays/tests/test_score_service.py`

**Step 1: Write the failing unit tests**

```python
import pytest

from gamedays.service.score_service import HalfScore, ScoreInputError, split_score


@pytest.mark.parametrize(
    ("half", "entered", "fh", "sh", "expected"),
    [
        (1, 10, 0, 0, HalfScore(10, 0)),
        (1, 10, 0, 7, HalfScore(10, 7)),      # correcting H1 keeps the H2 points
        (2, 20, 10, 0, HalfScore(10, 10)),
        (2, 20, 0, 0, HalfScore(0, 20)),      # only H2 entered
        (2, 15, 10, 10, HalfScore(10, 5)),    # downwards correction
    ],
)
def test_split_score(half, entered, fh, sh, expected):
    assert split_score(half, entered, fh, sh) == expected


@pytest.mark.parametrize("half", [0, 3, None, "1", True])
def test_half_must_be_one_or_two(half):
    with pytest.raises(ScoreInputError):
        split_score(half, 10, 0, 0)


@pytest.mark.parametrize("entered", [-1, 1.5, None, "10", True])
def test_entered_must_be_a_non_negative_integer(entered):
    with pytest.raises(ScoreInputError):
        split_score(1, entered, 0, 0)


def test_second_half_cannot_be_below_the_first_half():
    with pytest.raises(ScoreInputError):
        split_score(2, 7, 10, 0)


def test_nullable_stored_halves_count_as_zero():
    # Gameresult.fh/sh are nullable; the service coerces before split_score.
    assert split_score(2, 20, 0, 0) == HalfScore(0, 20)
```

**Step 2: Run it**

```bash
pytest gamedays/tests/test_score_service.py -v
```

Expected: FAIL — module missing.

**Step 3: Implement `split_score`**

```python
"""The one place that turns a cumulative score into the stored halves."""

from dataclasses import dataclass


class ScoreInputError(ValueError):
    """The requested score is not a valid cumulative half score."""


@dataclass(frozen=True)
class HalfScore:
    """One side's stored ``fh``/``sh`` after a cumulative entry."""

    fh: int
    sh: int


def _non_negative_int(value, field: str) -> int:
    # bool is an int subclass; a checkbox must not become 1.
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ScoreInputError(f"{field} must be a non-negative integer")
    return value


def split_score(half, entered, fh, sh) -> HalfScore:
    """Return the stored first/second-half pair for one side.

    ``half=1`` writes the first-half score and keeps the second half.
    ``half=2`` keeps the first half and derives the second-half delta, so the
    cumulative entry is the total the official sees on the board.
    """
    if isinstance(half, bool) or half not in (1, 2):
        raise ScoreInputError("half must be 1 or 2")
    entered = _non_negative_int(entered, "score")
    fh = _non_negative_int(fh, "first half")
    sh = _non_negative_int(sh, "second half")
    if half == 1:
        return HalfScore(fh=entered, sh=sh)
    if entered < fh:
        raise ScoreInputError(
            "the total cannot be below the first-half score"
        )
    return HalfScore(fh=fh, sh=entered - fh)
```

Keep the function pure; the ORM write lives in the next task. `set_cumulative_score`
reads `Gameresult.fh or 0` / `.sh or 0` (both nullable), calls `split_score`
once per side and writes the returned `HalfScore` into `Gameresult.fh` and
`.sh`.

**Step 4: Run it**

```bash
pytest gamedays/tests/test_score_service.py -v
```

Expected: PASS.

**Step 5: Commit**

```bash
git add gamedays/service/score_service.py gamedays/tests/test_score_service.py
git commit -s -m "feat(scorecard): add cumulative half-score arithmetic"
```

### Task 7.2: The write path

**Files:**
- Modify: `gamedays/service/score_service.py`
- Test: `gamedays/tests/test_score_service.py`

**Step 1: Write the failing DB test**

Create `gamedays/conftest.py` (shared by this module and
`gamedays/api/tests/test_game_score_api.py`):

```python
import pytest

from gameevents.models import GameEvent
from gameevents.service.append import append_submission
from gameevents.service.projector import GameEventValue
from gameevents.tests.api.support import make_game


@pytest.fixture
def v2_game():
    """A game with a home/away Gameresult pair and one canonical event.

    ``is_v2_owned`` is what makes ``record_result_correction`` write; use the
    same ``period/start`` marker the event-store tests use.
    """
    game, home, away = make_game("score-v2")
    append_submission(
        game,
        [
            GameEventValue(
                type=GameEvent.Type.PERIOD,
                code="start",
                period=1,
                client_id="score-fixture",
                payload={},
            )
        ],
        client_id="score-fixture",
        source=GameEvent.Source.V2,
        write_rows=True,
    )
    return game
```

Then `gamedays/tests/test_score_service.py`:

```python
import pytest

from gameevents.models import GameEvent
from gamedays.models import Gameresult
from gamedays.service.score_service import set_cumulative_score


def results(game):
    home = Gameresult.objects.get(gameinfo=game, isHome=True)
    away = Gameresult.objects.get(gameinfo=game, isHome=False)
    return home, away


def correction_payload(game):
    event = (
        GameEvent.objects.filter(game=game, type=GameEvent.Type.CORRECTION)
        .order_by("-seq")
        .first()
    )
    return None if event is None else event.payload


@pytest.mark.django_db
def test_writes_the_halves_and_a_result_correction(v2_game):
    set_cumulative_score(v2_game, half=1, home=10, away=20, author=None)
    set_cumulative_score(v2_game, half=2, home=20, away=30, author=None)

    home, away = results(v2_game)
    assert (home.fh, home.sh, home.fh + home.sh) == (10, 10, 20)
    assert (away.fh, away.sh, away.fh + away.sh) == (20, 10, 30)
    assert correction_payload(v2_game) == {
        "home": 20,
        "away": 30,
        "before": {"home": 10, "away": 20},
    }


@pytest.mark.django_db
def test_only_the_second_half_means_a_zero_first_half(v2_game):
    set_cumulative_score(v2_game, half=2, home=20, away=30, author=None)

    home, away = results(v2_game)
    assert (home.fh, home.sh, home.fh + home.sh) == (0, 20, 20)
    assert (away.fh, away.sh, away.fh + away.sh) == (0, 30, 30)
```

Use the project's existing game fixtures; the test must also cover a legacy
game (no correction), a nullable `fh`/`sh` row, and the incomplete-result path
(no home/away rows). Put `v2_game` in `gamedays/conftest.py` (or a small
shared helper module) so `gamedays/api/tests/test_game_score_api.py` can use
the same fixture instead of redefining it.

**Step 2: Run it**

```bash
pytest gamedays/tests/test_score_service.py -v
```

Expected: FAIL — `set_cumulative_score` missing.

**Step 3: Implement the write**

- Wrap the write in `with transaction.atomic():` so a correction failure
  cannot leave `Gameresult` ahead of the log.
- Lock in the same order as the result view: `Gameresult` rows first, then
  `Gameinfo` (`select_for_update`).
- Read both rows; if either is missing, raise a domain error the view maps to
  `400`/`404` (decide in the test).
- Coerce the nullable stored values: `fh = row.fh or 0`,
  `sh = max(0, row.sh or 0)` (old rows may carry a negative `sh` from the
  permissive staff path; the new rule must not choke on them).
- Compute with `split_score` for the home and away sides.
- Update both rows with `updated_at=timezone.now()` (the queryset `.update()`
  bypasses `auto_now`).
- Bump the game row so the games ETag changes: `game.save(update_fields=["updated_at"])`.
- Call `record_result_correction` via a **local import** inside the function
  (avoid the `gamedays` ↔ `gameevents` import cycle; `gameevents/service/result.py`
  already imports `gamedays.models`). Let `NegativeResult`/`InvalidEnvelope`
  propagate; the view catches them.
- Call `designer_hooks.sync_canvas_node_scores` with the stored halves and the
  new totals, exactly like the staff result view (`gamedays/api/views.py:675`).
- Return a small dict with `half`, `home`, `away`, and the stored halves.
- Do not change `game.status`; finishing is a separate endpoint.

**Step 4: Run it**

```bash
pytest gamedays/tests/test_score_service.py -v
```

Expected: PASS.

**Step 5: Commit**

```bash
git add gamedays/service/score_service.py gamedays/tests/test_score_service.py
git commit -s -m "feat(scorecard): write a cumulative score into Gameresult"
```

### Task 7.3: The endpoint and route

**Files:**
- Modify: `gamedays/constants.py`
- Modify: `gamedays/api/urls.py`
- Modify: `gamedays/api/game_views.py`
- Test: `gamedays/api/tests/test_game_score_api.py`

**Step 1: Write the failing API tests**

Define the login and the request helper once; the view is `IsAuthenticated`,
so every test logs in:

```python
import pytest
from rest_framework.reverse import reverse

from gameevents.tests.api.support import lock_device, login, make_game
from gamedays.constants import API_GAME_SCORE
from gamedays.models import Gameinfo


def put_score(client, game, **body):
    return client.put(
        reverse(API_GAME_SCORE, kwargs={"pk": game.pk}),
        body,
        content_type="application/json",
    )


# `v2_game` comes from gamedays/conftest.py; do not redefine it here.


@pytest.mark.django_db
def test_put_score_returns_the_new_total(client, v2_game):
    login(client)
    response = put_score(client, v2_game, half=1, home=10, away=20)

    assert response.status_code == 200
    assert response.json()["home"] == 10
    assert response.json()["away"] == 20


@pytest.mark.django_db
def test_second_half_derives_the_delta(client, v2_game):
    login(client)
    put_score(client, v2_game, half=1, home=10, away=20)
    response = put_score(client, v2_game, half=2, home=20, away=30)

    assert response.json()["fh"] == {"home": 10, "away": 20}
    assert response.json()["sh"] == {"home": 10, "away": 10}
    assert response.json()["home"] == 20
    assert response.json()["away"] == 30


@pytest.mark.django_db
def test_rejects_a_second_half_below_the_first(client, v2_game):
    login(client)
    put_score(client, v2_game, half=1, home=10, away=20)
    response = put_score(client, v2_game, half=2, home=7, away=20)

    assert response.status_code == 400


@pytest.mark.django_db
def test_rejects_a_finished_game(client, v2_game):
    login(client)
    Gameinfo.objects.filter(pk=v2_game.pk).update(status=Gameinfo.STATUS_COMPLETED)

    response = put_score(client, v2_game, half=1, home=1, away=0)

    assert response.status_code == 409


@pytest.mark.django_db
def test_rejects_another_device(client, v2_game):
    login(client)
    lock_device(v2_game, "device-a")

    response = client.put(
        reverse(API_GAME_SCORE, kwargs={"pk": v2_game.pk}),
        {"half": 1, "home": 1, "away": 0},
        content_type="application/json",
        HTTP_X_SCORECARD_DEVICE="device-b",
    )

    assert response.status_code == 409
```

Add the `assertNumQueries` / `django_assert_num_queries` wrapper and the
invalid-input cases (`half: True`, negative, missing).

**Step 2: Run it**

```bash
pytest gamedays/api/tests/test_game_score_api.py -v
```

Expected: FAIL — 404, route missing.

**Step 3: Add the view**

```python
from gameevents.service.result import NegativeResult
from gamedays.service.score_service import ScoreInputError, set_cumulative_score


class GameScoreAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def put(self, request, pk):
        game = get_object_or_404(Gameinfo, pk=pk)
        finished = finished_game_response(game)
        if finished is not None:
            return finished
        conflict = device_lock_response(request, pk)
        if conflict is not None:
            return conflict
        try:
            answer = set_cumulative_score(
                game,
                half=request.data.get("half"),
                home=request.data.get("home"),
                away=request.data.get("away"),
                author=request.user,
            )
        except ScoreInputError as error:
            return Response({"detail": str(error)}, status=400)
        except NegativeResult:
            return Response(
                {
                    "detail": "The result cannot be recorded: each team's "
                    "score must be a non-negative number."
                },
                status=400,
            )
        except InvalidEnvelope:
            logger.exception(
                "Score edit of game %s could not be recorded in its event log",
                game.pk,
            )
            return Response(
                {
                    "detail": "The result cannot be recorded in this game's "
                    "event log. Please contact an administrator."
                },
                status=400,
            )
        return Response(answer)
```

`set_cumulative_score` already wraps `transaction.atomic()`, so an exception
rolls back `Gameresult` and the correction together. Do **not** catch inside
the atomic block; the view returns the fixed messages above.

Add `API_GAME_SCORE = "api-game-score"` to `gamedays/constants.py` and the
route next to possession:

```python
path("game/<int:pk>/score", GameScoreAPIView.as_view(), name=API_GAME_SCORE),
```

`IsAuthenticated`, `transaction`, `logger`, `InvalidEnvelope` and
`finished_game_response` are already imported in `game_views.py`. Add
`get_object_or_404` from `django.shortcuts`, `NegativeResult` from
`gameevents.service.result`, and the score-service import. Do not reuse
`GameResultUpdateAPIView`'s staff permission; the scorecard official is not the
gameday author.

**Step 4: Run it**

```bash
pytest gamedays/api/tests/test_game_score_api.py -v
pytest gamedays/tests/test_game_views.py -v
```

Expected: PASS. The existing possession tests pin the device-lock behavior; the
new endpoint mirrors it.

**Step 5: Commit**

```bash
git add gamedays/constants.py gamedays/api/urls.py gamedays/api/game_views.py \
        gamedays/api/tests/test_game_score_api.py
git commit -s -m "feat(scorecard): add a device-locked score endpoint"
```

### Task 7.4: One half-score rule for both result writers

**Files:**
- Modify: `gamedays/api/views.py:609-638`
- Test: `gamedays/api/tests/test_game_result_designer_sync.py` (or the
  existing result-edit tests)

The staff `PATCH /api/gameinfo/<pk>/result/` already computes
`sh = final - fh` (`views.py:609-638`). Do not ship a second rule in
`score_service.py`.

**Current behavior (verified):** a `final_score` below the first half stores a
negative `sh` and commits. `NegativeResult` does not fire because
`fh + sh == final`, which is still non-negative. This task **intentionally
tightens** the staff path: both writers reject a final below the first half
with `400` and roll back. That is a behavior change for the staff result edit;
it must be in the PR description.

**Step 1: Characterization tests first**

Add/adjust tests for the **current** result edit and pin the behavior change:

- `halftime_score` only → `fh` set, `sh` untouched.
- `halftime_score` then `final_score` → `sh = final - fh`.
- `final_score` only → `fh` stays the stored value (not 0).
- A final below the first half → **currently** stores a negative `sh`; after
  this task it returns `400` and leaves `Gameresult` unchanged. Write the
  characterization first (it documents the old behavior), then change the
  expectation in the same commit as the refactor.
- Missing `Gameresult` rows are tolerated by the current `.first()` + `0`
  fallback; keep that behavior (do not turn it into a 404/500).

Run them against the current code; the characterization cases must pass before
the refactor:

```bash
pytest gamedays/api/tests/test_game_result_designer_sync.py -v
```

**Step 2: Replace the arithmetic**

Use `split_score` for both branches, preserving the view's `.first()` + `0`
tolerance for a missing result row and its status/completion behavior:

```python
from gamedays.service.score_service import ScoreInputError, split_score

# inside the existing transaction.atomic() and locks
home_result = Gameresult.objects.filter(gameinfo=game, isHome=True).first()
away_result = Gameresult.objects.filter(gameinfo=game, isHome=False).first()
home_fh = (home_result.fh if home_result else 0) or 0
away_fh = (away_result.fh if away_result else 0) or 0
home_sh = max(0, (home_result.sh if home_result else 0) or 0)
away_sh = max(0, (away_result.sh if away_result else 0) or 0)

try:
    if halftime_score is not None:
        home = split_score(1, halftime_score.get("home", 0),
                           home_fh, home_sh)
        away = split_score(1, halftime_score.get("away", 0),
                           away_fh, away_sh)
        home_fh, away_fh = home.fh, away.fh

    if final_score is not None:
        home = split_score(2, final_score.get("home", 0),
                           home_fh, home_sh)
        away = split_score(2, final_score.get("away", 0),
                           away_fh, away_sh)
except ScoreInputError:
    # Deliberate tightening: a final below the first half is a 400,
    # not a committed negative second half.
    transaction.set_rollback(True)
    return Response(
        {"detail": "The final score cannot be below the first-half score."},
        status=400,
    )
```

Keep the existing `transaction.atomic()`, locks, `record_result_correction`
and rollback. The `.filter(...).update(...)` writes stay unchanged; a missing
row still means "no row to update", exactly as today. If the characterization
tests change behavior beyond the intentional 400, stop and flag it instead of
weakening them.

**Step 3: Run it**

```bash
pytest gamedays/api/tests/test_game_result_designer_sync.py -v
pytest gamedays/api/tests/test_game_score_api.py -v
pytest gamedays/tests/test_score_service.py -v
```

Expected: PASS.

**Step 4: Commit**

```bash
git add gamedays/api/views.py gamedays/api/tests/test_game_result_designer_sync.py
git commit -s -m "refactor(gamedays): share the half-score rule with the result edit"
```

**Risk / rollback:** This touches the staff result edit, which is a live
write path. The characterization tests are the guard; if they cannot be made
green without behavior changes, ship PR 7 without this task and open a
follow-up. The scorecard endpoint itself does not depend on the refactor.

**Risk / rollback:** The endpoint writes the same two tables a staff result
edit writes; the correction keeps the ticker consistent. The main risk is the
status: this endpoint must **not** complete the game. The test asserts
`game.status` is unchanged. Revert the route and view; the service is unused.

---

## 11. PR 8 — Frontend: tap the score to enter the exact score

**Branch:** `feat/scorecard-score-dialog` (base `feat/scorecard-score-endpoint`)
**Feedback:** item 9b
**Depends on:** PR 7
**Size:** M
**Files:**

- Create: `scorecard_v2/src/api/score.ts`
- Create: `scorecard_v2/src/api/score.test.ts`
- Create: `scorecard_v2/src/components/sheets/ScoreSheet.tsx`
- Create: `scorecard_v2/src/components/sheets/ScoreSheet.test.tsx`
- Modify: `scorecard_v2/src/components/ScoreHeader.tsx`
- Modify: `scorecard_v2/src/components/ScoreHeader.test.tsx`
- Modify: `scorecard_v2/src/screens/tracking-flow/TrackingPanels.tsx`
- Modify: `scorecard_v2/src/screens/tracking-flow/TrackingSheets.tsx`
- Modify: `scorecard_v2/src/screens/Tracking.tsx` (state + submit)
- Modify: `scorecard_v2/src/screens/Tracking.test.tsx`
- Modify: `scorecard_v2/src/styles/app.css` (score button + sheet fields)
- Modify: `league_manager/help/content/spieltag-v2.de.md`

**Acceptance criteria:**

- Tapping the score opens a dialog with both teams and their **current total**.
- In the first half the entry writes the first-half score; in the second half
  it writes the cumulative total and the backend derives the second-half
  points.
- The dialog previews the split, e.g. `1. Halbzeit 10:20 · 2. Halbzeit
  10:10 · Endstand 20:30`.
- A second-half entry below the stored first-half score is blocked in the UI
  with the same rule as the backend.
- Saving refreshes the official log/score and leaves the play-by-play rows
  untouched.
- Offline: the primary action is disabled with “Nur online möglich”; no op is
  queued (D4).
- The action is keyboard/touch reachable and labelled “Spielstand
  korrigieren”.

### Task 8.1: The API call

**Files:**
- Create: `scorecard_v2/src/api/score.ts`
- Create: `scorecard_v2/src/api/score.test.ts`

**Step 1: Write the failing test**

```ts
it("puts the cumulative score for the half", async () => {
  const fetch = vi.spyOn(globalThis, "fetch").mockResolvedValue(
    new Response(JSON.stringify({ home: 20, away: 30 }), { status: 200 }),
  );

  await putScore(7, { half: 2, home: 20, away: 30 });

  expect(fetch).toHaveBeenCalledWith(
    expect.stringContaining("/api/game/7/score"),
    expect.objectContaining({ method: "PUT" }),
  );
});
```

Use the project's fetch/CSRF test helper (`api/client-csrf.test.ts` shows the
shape) rather than a bare spy if the client wraps the request.

**Step 2: Run it**

```bash
npm --prefix scorecard_v2 run test -- run src/api/score.test.ts
```

Expected: FAIL — module missing.

**Step 3: Implement**

```ts
import { apiPut } from "./client";

export interface ScoreInput {
  half: 1 | 2;
  home: number;
  away: number;
}

export interface ScoreAnswer {
  half: 1 | 2;
  home: number;
  away: number;
  fh: { home: number; away: number };
  sh: { home: number; away: number };
}

export function putScore(gameId: number, input: ScoreInput): Promise<ScoreAnswer> {
  return apiPut<ScoreAnswer>(`/api/game/${gameId}/score`, input);
}
```

**Step 4: Run it**

```bash
npm --prefix scorecard_v2 run test -- run src/api/score.test.ts
```

Expected: PASS.

**Step 5: Commit**

```bash
git add scorecard_v2/src/api/score.ts scorecard_v2/src/api/score.test.ts
git commit -s -m "feat(scorecard): call the score endpoint"
```

### Task 8.2: The score sheet

**Files:**
- Create: `scorecard_v2/src/components/sheets/ScoreSheet.tsx`
- Create: `scorecard_v2/src/components/sheets/ScoreSheet.test.tsx`

**Step 1: Write the failing tests**

```ts
it("prefills the current total and previews the split in the second half", () => {
  render(
    <ScoreSheet
      away={{ name: "Wolves", score: 30, firsthalf: 20 }}
      half={2}
      home={{ name: "Ravens", score: 20, firsthalf: 10 }}
      onClose={vi.fn()}
      onSubmit={vi.fn(async () => undefined)}
    />,
  );

  expect(screen.getByRole("textbox", { name: /Ravens/ })).toHaveValue("20");
  expect(screen.getByRole("textbox", { name: /Wolves/ })).toHaveValue("30");
  expect(screen.getByText(/1. Halbzeit 10:20/)).toBeInTheDocument();
  expect(screen.getByText(/2. Halbzeit 10:10/)).toBeInTheDocument();
  expect(screen.getByText(/Endstand 20:30/)).toBeInTheDocument();
});

it("blocks a second-half total below the first half", async () => {
  const onSubmit = vi.fn(async () => undefined);
  render(
    <ScoreSheet
      away={{ name: "Wolves", score: 20, firsthalf: 20 }}
      half={2}
      home={{ name: "Ravens", score: 20, firsthalf: 10 }}
      onClose={vi.fn()}
      onSubmit={onSubmit}
    />,
  );

  await userEvent.clear(screen.getByRole("textbox", { name: /Ravens/ }));
  await userEvent.type(screen.getByRole("textbox", { name: /Ravens/ }), "7");

  expect(screen.getByText(/mindestens 10/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Spielstand speichern" })).toBeDisabled();
  expect(onSubmit).not.toHaveBeenCalled();
});

it("submits the cumulative entry", async () => {
  const onSubmit = vi.fn(async () => undefined);
  render(
    <ScoreSheet
      away={{ name: "Wolves", score: 30, firsthalf: 20 }}
      half={2}
      home={{ name: "Ravens", score: 20, firsthalf: 10 }}
      onClose={vi.fn()}
      onSubmit={onSubmit}
    />,
  );

  await userEvent.click(screen.getByRole("button", { name: "Spielstand speichern" }));

  expect(onSubmit).toHaveBeenCalledWith({ half: 2, home: 20, away: 30 });
});
```

**Step 2: Run it**

```bash
npm --prefix scorecard_v2 run test -- run src/components/sheets/ScoreSheet.test.tsx
```

Expected: FAIL — component missing.

**Step 3: Implement**

- Props: `home`/`away` as `{name, score, firsthalf}`; `half: 1 | 2`;
  `onSubmit(input)`; `onClose`.
- Render it inside `<Sheet title="Spielstand" …>`; the integration test finds
  the dialog by that accessible name.
- Two controlled numeric fields, prefilled with `score`, `inputMode="numeric"`,
  `pattern="[0-9]*"`.
- A live preview that computes the split exactly like the backend:
  `fh = firsthalf`; in half 2 `sh = entered - fh`; in half 1 `fh = entered`,
  `sh = score - firsthalf` (the existing second-half points).
- Disable save when an input is empty/non-numeric, when `half === 2` and an
  entry is below `firsthalf`, or while posting.
- Footer: `Spielstand speichern`; error via `errorMessage` like the other
  sheets.

**Step 4: Run it**

```bash
npm --prefix scorecard_v2 run test -- run src/components/sheets/ScoreSheet.test.tsx
```

Expected: PASS.

**Step 5: Commit**

```bash
git add scorecard_v2/src/components/sheets/ScoreSheet.tsx \
        scorecard_v2/src/components/sheets/ScoreSheet.test.tsx
git commit -s -m "feat(scorecard): add the exact-score sheet"
```

### Task 8.3: Make the score tappable

**Files:**
- Modify: `scorecard_v2/src/components/ScoreHeader.tsx`
- Modify: `scorecard_v2/src/components/ScoreHeader.test.tsx`

**Step 1: Write the failing test**

```ts
it("opens the score entry from the board", async () => {
  const onScore = vi.fn();
  render(<ScoreHeader {...baseProps} onScore={onScore} />);

  await userEvent.click(
    screen.getByRole("button", { name: "Spielstand korrigieren" }),
  );

  expect(onScore).toHaveBeenCalledTimes(1);
});
```

**Step 2: Run it**

```bash
npm --prefix scorecard_v2 run test -- run src/components/ScoreHeader.test.tsx
```

Expected: FAIL — the score is a `<p>`, not a button.

**Step 3: Wrap the score**

Add `onScore?: () => void` to `ScoreHeaderProps` and render:

```tsx
{onScore === undefined ? (
  <p className="score">…</p>
) : (
  <button
    aria-label="Spielstand korrigieren"
    className="score scorebtn"
    disabled={disabled}
    onClick={onScore}
    type="button"
  >
    …same two spans and the separator…
  </button>
)}
```

Keep the `.half` line outside the button. Add CSS for `.scorebtn` (reset
button styles, keep the score typography, add a visible focus ring and a
`title`/hint). Do not make the whole board clickable.

**Step 4: Run it**

```bash
npm --prefix scorecard_v2 run test -- run src/components/ScoreHeader.test.tsx
```

Expected: PASS.

**Step 5: Commit**

```bash
git add scorecard_v2/src/components/ScoreHeader.tsx \
        scorecard_v2/src/components/ScoreHeader.test.tsx \
        scorecard_v2/src/styles/app.css
git commit -s -m "feat(scorecard): make the board score tappable"
```

### Task 8.4: Wire the dialog into Tracking

**Files:**
- Modify: `scorecard_v2/src/screens/tracking-flow/TrackingPanels.tsx`
- Modify: `scorecard_v2/src/screens/tracking-flow/TrackingSheets.tsx`
- Modify: `scorecard_v2/src/screens/Tracking.tsx`
- Test: `scorecard_v2/src/screens/Tracking.test.tsx`

**Step 1: Write the failing integration test**

```ts
it("corrects the score from the board", async () => {
  // render a running game with the existing helper
  await userEvent.click(
    screen.getByRole("button", { name: "Spielstand korrigieren" }),
  );
  const sheet = screen.getByRole("dialog", { name: "Spielstand" });
  await userEvent.clear(within(sheet).getByRole("textbox", { name: /Ravens/ }));
  await userEvent.type(within(sheet).getByRole("textbox", { name: /Ravens/ }), "21");
  await userEvent.click(
    within(sheet).getByRole("button", { name: "Spielstand speichern" }),
  );

  expect(await screen.findByText("Spielstand gespeichert")).toBeInTheDocument();
  expect(
    await screen.findByRole("button", { name: /Ravens, 21 Punkte/ }),
  ).toBeInTheDocument();
});
```

**Step 2: Run it**

```bash
npm --prefix scorecard_v2 run test -- run src/screens/Tracking.test.tsx
```

Expected: FAIL — no sheet/handler.

**Step 3: Implement**

- `Tracking.tsx`: add `const [scoreOpen, setScoreOpen] = useState(false)` and a
  `saveScore` that:
  ```ts
  const answer = await putScore(game.id, input);
  await session.refresh();
  setConfirmation("Spielstand gespeichert");
  setScoreOpen(false);
  ```
  The `session.refresh()` is what replaces the board's score with the server's
  `GameLog`; do not hand-edit `log.home.score`. `confirmation` is the existing
  saved strip (`TrackingPanels.tsx:368-370`); it is what the integration test
  asserts. Clear `quick` so the strip shows no "Rückgängig" for a score edit.
- Pass `onScore={() => setScoreOpen(true)}` through `TrackingPanels` to
  `ScoreHeader`.
- In `TrackingSheets.tsx`, render `<ScoreSheet …>` when `scoreOpen`; pass
  `half` from `log.isFirstHalf ? 1 : 2`, and `home`/`away` with
  `score: log.home.score` and `firsthalf: log.home.firsthalf.score`.
- Offline: `disabled={!navigator.onLine}` on the save button plus a note
  “Nur online möglich.” Do not enqueue. If the request fails with a network
  error, show the standard error and keep the sheet open.
- Do not lock the tiles while the score sheet is open; `Sheet` already owns the
  modal.

**Step 4: Run it**

```bash
npm --prefix scorecard_v2 run test -- run src/screens/Tracking.test.tsx
npm --prefix scorecard_v2 run test:run
npm --prefix scorecard_v2 run eslint
npm --prefix scorecard_v2 run build
```

Expected: PASS.

**Step 5: Commit**

```bash
git add scorecard_v2/src/screens/Tracking.tsx \
        scorecard_v2/src/screens/tracking-flow/TrackingPanels.tsx \
        scorecard_v2/src/screens/tracking-flow/TrackingSheets.tsx \
        scorecard_v2/src/screens/Tracking.test.tsx
git commit -s -m "feat(scorecard): edit the exact score from the board"
```

### Task 8.5: Help topic

**Files:**
- Modify: `league_manager/help/content/spieltag-v2.de.md`

Add one paragraph under the board/score section: tap the score, enter the
current total, the app shows the half split, and the play-by-play is not
changed. Mention that it needs a connection.

**Step 1: Check the help tests**

```bash
pytest league_manager/tests -k help -v
```

Expected: PASS.

**Step 2: Commit**

```bash
git add league_manager/help/content/spieltag-v2.de.md
git commit -s -m "docs(help): describe the exact-score entry"
```

**Risk / rollback:** The score dialog is additive; the board's old display
remains when `onScore` is undefined (other screens/tests). The backend
correction is the risk; the PR 7 tests cover the projection. If the endpoint
must be rolled back, the dialog's PUT fails visibly and the board stays on the
server's last score — no queued op, no silent divergence.

---

## 12. Test matrix (review at a glance)

| Feedback | Unit | Integration | Backend | Device |
|---|---|---|---|---|
| 1 Interception | `drive.test.ts` (existing), `PlaySheet.test.tsx`, `SeriesSheet.test.tsx` | `Tracking.test.tsx` save payload | — | stage: catch B4 + 5 → A9; override B20 → A20 |
| 2 Pass edit defense | `EditSheet.test.tsx` | `Tracking.test.tsx` | — | — |
| 3 TD label | `PlaySheet.test.tsx` | — | — | — |
| 4 Penalty aliases | `PenaltySheet.test.tsx` | — | `test_rules_definition.py` | — |
| 5 Challenge 250 | `ChallengeSheet.test.tsx`, `EditSheet.test.tsx` | — | `test_challenge_length.py` (envelope + legacy + non-string) | — |
| 6 Spielzeit keyboard | `Sheet.test.tsx` (viewport + `node === null`) | — | — | iPhone + Android |
| 7 Auszeit scroll | `Sheet.test.tsx` (touch-action is CSS) | — | — | iPhone + Android |
| 8 Leave guard | `leaveGuard.test.ts` (cancel/confirm/cleanup/double-pop/no beforeunload), `App.test.tsx` (one sentinel) | `flow.failures.test.tsx` (#2204) | — | swipe-back; **no** reload prompt |
| 9 Score endpoint | `test_score_service.py` (None, bool half, errors) | — | `test_game_score_api.py` (login, fixture, 400/409, queries), result-view characterization | — |
| 9 Score dialog | `ScoreSheet.test.tsx`, `ScoreHeader.test.tsx`, `score.test.ts` | `Tracking.test.tsx` (confirmation + refreshed board) | — | stage: H1, H2, correction |

---

## 13. Staging checklist (after PR 1–8 are on stage)

Use a real game on `stage.leaguesphere.app`, two phones if possible.

1. **Interception:** pass, Interception, catch `B4`, return `5` → preview
   `Nächster Ballbesitz: … A9`; save; the board shows the opponent on `A9`; the
   log row reads the catch/return, not a second manual spot. Repeat with the
   optional override `B20` (throwing offence's view) → preview `A20`.
2. **Pass edit:** edit a `Pass unvollständig`, add defense `11`, save; reopen
   → defense is `11` and the row says `Deflection #11`; edit again, choose
   “Ohne Nummer”, save → `Deflection` is gone.
3. **Touchdown:** open Spielzug → Pass; the result reads `Touchdown`.
4. **Penalty:** type `IKD` and `il kon de`; both list “illegaler Kontakt
   Defense” first; `IKO` lists Offense.
5. **Challenge:** paste 260 characters; the field stops at 250; save; the log
   shows the full 250; the row survives a reload. The legacy scorecard entry
   is covered by the backend test, not by the v2 UI.
6. **Spielzeit:** tap the minutes field on a phone; the sheet and footer stay
   above the keyboard; type `08:12`, save.
7. **Auszeit:** open it; drag from the history, the fields and the footer; all
   scroll; the countdown still starts and ends.
8. **Leave guard:** swipe back → dialog; cancel → same game; confirm → leaves;
   the in-app back button does not prompt; **reload does not prompt** (#2204).
9. **Score:** H1 enter `10:20`; board `10:20`; H2 enter `20:30`; board
   `20:30`, finalize screen shows H1 `10:20` / H2 `10:10`; correct H2 down to
   `15:20`; board `15:20`, H2 `5:0`; the ticker matches after a reload.

Record any deviation as a product finding, not as a test tweak.

---

## 14. Open questions for the reviewer

1. **D1:** The optional override is entered in the throwing offence's view and
   mirrored; confirm the label “Ball tot bei (optional, Sicht …)” is clear, or
   whether the field should be hidden until tapped.
2. **D2:** Is 500 the right storage width, or should `TeamLog.input` become a
   `TextField`? 500 is the smaller migration and covers 250 + room.
3. **D4:** Does the field need offline score entry in the same release? If yes,
   PR 8 grows a `score` op kind and a last-write-wins rule against queued
   events; that is a separate design.
4. **D5:** Should a score correction be visible as a log row for the officials
   (“Spielstand korrigiert”)? The current staff path writes no row; a visible
   row would need a new event type and a projector case.
5. **PR 7 permission:** confirm that any authenticated scorecard official may
   set the score, or only the device holding the lock (proposed: device lock +
   authenticated, same as possession).
6. **D6:** #2204 removed `beforeunload`; this plan keeps that and adds only the
   popstate confirmation. Confirm that reload/close should stay unguarded.

---

## 15. Handoff

After sign-off, execute bottom-up in one native `gh stack` chain:

1. PR 1 → PR 8 in the order of §2, adding each layer with `gh stack add`
   after the previous layer is committed.
2. `gh stack submit --auto` creates the draft PRs; `gh stack view --json`
   verifies the chain and bases.
3. Review/fix each layer, then `gh stack rebase --upstack` after a lower-layer
   change.
4. Stage checklist (§13), then the human merges bottom-up with
   `gh stack merge --yes` (agents never merge).

**REQUIRED SUB-SKILL for execution:** `executing-plans` plus `gh-stack` for
the single native stack; `subagent-driven-development` if one fresh helper per
task is preferred.

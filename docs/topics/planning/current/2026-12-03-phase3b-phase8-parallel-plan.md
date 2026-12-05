# Phase 3b (N4) and Phase 8 (N5): parallel implementation plan (2026-12-03)

> **Status:** proposed, for user approval. The two parent issues are drafted in §9 and are
> filed only after approval.
> **Baseline:** `master` at `ef0f65f` (release 6.6.3). Every count below was re-measured there.
> Line numbers drift, so re-check them at the start of each workstream.
> **Builds on:** the [roadmap](./2026-11-25-architecture-remediation-roadmap.md) (decisions
> §4 still apply), the [2026-11-28 SOLID scan](./2026-11-28-solid-architecture-scan.md)
> (findings B4/B8/F3/F4/F5/F7/F8), and the archived
> [Phase 3](../history/2026-11-25-phase3-plan.md) and
> [Phase 5](../history/2026-11-25-phase5-plan.md) plans, whose deferred items are listed in §1.3.
> **Not in scope:** RBAC (#2594). It is planned in its own PR (#2601), and this plan avoids
> changing permission behaviour (§2.5).

This plan is meant to be run by **several agents at once**. Each workstream (§3, §4) owns a
fixed set of files, has its own branch and PR stack, and lists its dependencies. If an agent
keeps to the files it owns and to the shared-file protocol (§2.3), it cannot conflict with a
parallel agent. §8 is the brief to give each agent.

---

## 1. Where we start

### 1.1 What is done

Phases 0–5 (#2536–#2541) and the scan's follow-ups Q, 6 and 7 (#2624–#2626) are merged and their
issues are closed. The gates this plan relies on are all on master:

- the branch-coverage gates for changed backend and frontend functions;
- the diff-scoped query-assertion gate;
- the 900-line source size budget;
- the `.importlinter` layer contracts;
- the frontend boundary rules (`scripts/check_frontend_boundaries.py` and the per-app ESLint
  config);
- the backend and frontend equivalence harness on the agent stage (`scripts/equivalence/`);
- `npm run verify` in each app.

### 1.2 What is still open (measured at `ef0f65f`)

**N4: second split wave (scan B4, F4, F5, F8).**

| File | Lines | Problem |
|---|---:|---|
| `gameday_designer/src/hooks/useFlowValidation.ts` | 1,567 | 25 rule functions; the hook itself is 12 lines. It should be a rule registry. |
| `scorecard_v2/src/components/sheets/PlaySheet.tsx` | 1,077 | Several steps of a wizard in one component |
| `scorecard_v2/src/offline/sync.ts` | 960 | Queue, transport, retry and conflict handling in one module |
| `gameday_designer/src/components/ListDesignerApp.tsx` | 920 | Orchestration, plus direct API calls |
| `officials/selfservice.py` | 910 | Moodle identity, name matching, permission predicates and 8 views |
| `gameday_designer/views.py` | 898 | `ScheduleTemplateViewSet` (:64–509) and the Swiss views. `_flatten_errors` is duplicated at :779 and :887. |
| `scorecard_v2/src/components/sheets/PenaltySheet.tsx` | 848 | Same pattern as `PlaySheet` |
| `gamedays/api/views.py` | 813 | `GamedayViewSet` (:140–410) and `GameResultUpdateAPIView.patch` (:572–709, ~140 lines) |
| `home/service/home_service.py` | 767 | 20 private card builders behind one `build_context` |

Oversized props types (top-level members):

| Props type | Members |
|---|---:|
| `TrackingPanelsProps` (`scorecard_v2/src/screens/tracking-flow/TrackingPanels.tsx:63`) | **114** (the scan counted 110) |
| `ListCanvasProps` | 59 |
| `FieldSectionProps` | 31 |
| `StageSectionProps` | 28 |
| `GameTableProps` | 25 |

11 designer component files import `api/*` modules directly (scan F8). Phase 5 §R15 deferred
the ESLint rule against this because it would have landed red.

**N5: shared domain contract (scan B8, F3, F7).**

- **No OpenAPI schema.** API types are written by hand: `Gameday` 4× (designer, liveticker v2,
  passcheck, scorecard_v2), `Game` 3×, `Team` 2×, `TeamDirectoryEntry` 2× (share, scorecard_v2)
  and `CurrentUser` 2× (designer, scorecard_v2).
- **Event names copied as string literals.**
  - `"Touchdown"` appears in 8 backend production modules and 14 frontend app files (plus 2
    `hardening/` scripts).
  - The same grouping if-chain is pasted in `gamedays/service/gamelog.py:319` and
    `gamedays/api/serializers.py:358`.
  - `scorecard_v2/src/components/EventLog.tsx` switches on display names.
- **Some of it is already in place.** The sport definition (`gameevents/sport/flag_football_5v5.json`)
  is loaded and validated by `gameevents/service/rules.py` and is served whole by `ConfigRules`
  (`gamedays/api/game_device_views.py:148`).
- **The wire names are stored data.** Values such as `"Touchdown"` are persisted in
  `TeamLog.event`. They are wire values and must stay byte-identical. Only where they are
  *spelled* in code moves.

### 1.3 Items deferred to this plan by earlier phases

- **From Phase 5 §R15:** an ESLint rule that components may not import `api/*`. It is N4
  workstream G (§3.10).
- **From Phase 5 §R16:**
  - props types of at most 25 members;
  - no new radon grade E;
  - grandfathered giants may not grow.

  These are also in G.
- **From the Phase 5 size budget:** the files over 900 lines are grandfathered "until N4". After
  N4, the grandfather list must be empty for orchestration code.

---

## 2. How the parallel work is organised

### 2.1 Workstreams and waves

```text
Wave A (start now, all in parallel)
  N4: BE1 BE2 BE3 BE4 FE1 FE2 FE3 FE4 FE5 FE6
  N5: C1 V1
Wave B (each starts when the stream it waits for is merged)
  N5: C2 (after C1)   V2 (after V1)   C1b (after BE2 + BE3)
Wave C
  N5: C3a–e (after C2)   V3a (after V2 + FE3 + FE4)   V3b, V3c (after V2)
  N4: G (after all N4 streams)        N5: G8 (after all C3* + V3*)
```

There is no dependency between N4 and N5 except the four edges above: C1b waits for BE2/BE3,
and V3a waits for FE3/FE4. Those edges exist because the streams would edit the same files.

### 2.2 File ownership

A workstream may edit **only** the files listed under "Owns" in its section, plus the new files
it creates under the paths it names, plus the tests of those files. If an agent needs a file it
does not own, it stops and asks the coordinator. It does not edit the file and rebase later.

### 2.3 Shared-file protocol

Some files are touched by several streams. For each one, the rule:

| File | Who may edit | Rule |
|---|---|---|
| `.circleci/scope-mapping.txt`, `scope-exclude.txt` | any stream that adds a new top-level path | Append-only, in the block for that app. On a conflict, keep both lines. |
| `pyproject.toml`, `uv.lock` | C1 (drf-spectacular), G (radon) | One dependency per stream. Regenerate `uv.lock` after rebasing; never hand-merge it. |
| `league_manager/settings/base.py` | C1 only | Add one `SPECTACULAR_SETTINGS` block and one `INSTALLED_APPS` line. The open chat-copilot stack (#2701–#2708) also edits this file, so rebase onto whichever merges first. |
| `packages/ls-client/src/index.ts`, `package.json` | C2, V2 | Append-only exports. The second stream to merge rebases. |
| app `eslint.config.mjs`, `scripts/check_frontend_boundaries.py` | G, G8 | No other stream changes lint config. If a stream's code trips a rule, it fixes the code, not the rule. |
| `AGENTS.md`, `docs/topics/guides/*` | G, G8 | Other streams list doc changes in their PR body. The gate stream folds them in. |
| module `AGENTS.md` (e.g. `officials/AGENTS.md`) | the stream that owns the module's split | Update the "key files" list in the same PR. |

### 2.4 Branches, stacks and merging

- **Branches.**
  - Each workstream branches from `origin/master` as `n4-<id>-<layer>` or `n5-<id>-<layer>`
    (e.g. `n4-be1-characterize`, `n4-be1-extract`).
  - It submits a small `gh stack` of PRs: ready for review, never drafts, signed commits
    (`git commit -s`), conventional commit messages.
- **Two-commit extraction** (from Phase 3):
  1. Commit A adds characterization tests that pin the current behaviour, including query
     counts.
  2. Commit B moves the code, and the same tests pass unchanged.

  Moved functions need 100% branch coverage (the existing gates check it).
- **The agent never merges.**
  - The user merges each stack bottom-up.
  - Streams in the same wave merge in any order.
  - After a merge, the other open streams rebase onto `origin/master` (use `git config
    rerere.enabled true`).
- **Claiming a stream.**
  - Comment on the parent issue (§9): `claiming <id>`.
  - Then push the first branch.
  - One agent per stream at a time.

### 2.5 Behaviour and permissions

- **No behaviour change.**
  - Both phases change structure only: no UX change, no payload change, no schema migration.
  - The one exception is additive: V1 adds an `events` key to the `ConfigRules` response. It is
    declared as an intended diff.
- **RBAC (#2601/#2594).**
  - Permission predicates move *verbatim* into a module that RBAC can later fold into its
    policy kernel: `can_edit_official`, `can_reclaim_official`, `can_take_over_typed_name`,
    `SelfServiceWriteMixin.dispatch`, `_check_gameday_mutation_permission`.
  - No predicate is rewritten, merged or renamed in this plan.

### 2.6 Equivalence on one shared stage

There is one agent stage with one `cand` slot (see the `agent-stage` skill). Parallel streams
must therefore queue for it:

1. At the start of each wave, the coordinator builds `agent-ref` from the master SHA of that
   wave and has the laptop re-apply `ls.agent.stage`.
2. **Noise floor first.** ref is compared with ref, and both the backend and the frontend
   harness must report zero diffs.
3. Each stream posts its PR with the equivalence section marked **PENDING**. The section names
   which backend probes, write scenarios and frontend journeys witness the change (§3/§4 list
   them per stream).
4. The coordinator works through a **FIFO stage queue**, one PR head at a time:
   - `gh workflow run deploy.yaml -f agent_tag=agent-candidate -f agent_candidate_ref=<head>`;
   - wait until `/health/version/` reports that SHA;
   - run the backend and frontend harness;
   - post the redacted report on the PR.
5. A report that is more than one rebase old is re-run before merge.
6. When master moves by a merge that changes runtime code, the coordinator rebuilds `agent-ref`
   before the next run. Otherwise the earlier merge shows up as a diff.

Streams that change only types or tests (C3*, most of G and G8) still need one clean frontend
run per app. Types are erased at build time, so any diff there is a real bug.

### 2.7 Verification per PR

This is the same checklist as AGENTS.md:

- `pytest` on the affected shards; `black --check .`;
- `npm run verify` in every app touched;
- `python3 scripts/check_scope_coverage.py`;
- `python3 scripts/check_app_boundaries.py --root .`;
- `lint-imports`;
- `python3 scripts/check_branch_coverage.py` and `check_frontend_branch_coverage.py` on the
  shard;
- `python3 scripts/check_query_assertions.py --base origin/master`;
- `python3 scripts/check_source_size_budget.py --base origin/master`.

---

## 3. N4: Phase 3b, second split wave

Exit for the whole phase:

- no orchestration file above 900 lines in the modules named here;
- no props type above 25 top-level members in the files named here;
- behaviour preserved, with equivalence clean;
- gate G merged.

### 3.1 BE1: `officials/selfservice.py`

- **Owns:**
  - `officials/selfservice.py`;
  - the new package `officials/selfservice/`;
  - `officials/urls.py` (import paths only);
  - `officials/AGENTS.md`.
- **Do not touch:** `officials/views.py`. Its `MOODLE_LOGGED_IN_USER` and identity reads belong
  to RBAC.
- **Approach.** Turn the module into a package with the same import path, and re-export the
  public names from `__init__.py` so `home` and the tests keep working:
  - `identity.py`: remember cookie, `restore_moodle_session`, name matching (`_tokens`,
    `name_matches_official`, `official_name_in_typed_name`);
  - `policy.py`: the four predicates from §2.5, moved verbatim;
  - `navigation.py`: `safe_next`, `login_url_for`, the `*_url` helpers;
  - `views/`: claim/unassign, add assignment, my assignments, external games, DFFL delete. Each
    file holds a few hundred lines.
- **Tests first:**
  - pin every predicate branch;
  - pin the redirect targets of `safe_next`;
  - pin the GET/POST of each view, with query counts.
- **Equivalence:** the `officials_pages` journey and the officials signup write scenario.

### 3.2 BE2: `gameday_designer/views.py`

- **Owns:**
  - `gameday_designer/views.py`;
  - the new `gameday_designer/views/` package, or sibling modules `views_templates.py` and
    `views_swiss.py`;
  - the new `gameday_designer/service/template_actions.py`;
  - `gameday_designer/urls.py` (imports only).
- **Approach:**
  - Move the bodies of the `apply`, `clone`, `validate`, `preview`, `save_from_designer` and
    `usage` actions into service functions. The actions become thin adapters.
  - Move the five Swiss views into their own module, with one shared `_flatten_errors`.
- **Tests first:** status codes and bodies of each action, including the error paths; the query
  counts of `apply`/`clone`/`save_from_designer`.
- **Equivalence:** the designer publish write scenario, template probes and the
  `designer_gametable` journey.

### 3.3 BE3: `gamedays/api/views.py`

- **Owns:**
  - `gamedays/api/views.py`;
  - the new `gamedays/api/gameday_views.py` and `gamedays/api/result_views.py`;
  - the new `gamedays/service/result_update_service.py` and
    `gamedays/service/gameday_publish_service.py`;
  - `gamedays/api/urls.py` (imports only).
- **Do not touch:** `gamedays/api/game_views.py`, `game_device_views.py`, `write_guards.py`.
- **Approach:**
  - Extract `GameResultUpdateAPIView.patch` into a service.
  - Extract `GamedayViewSet.publish`, `designer_state` and `migration_plan` into services.
  - Split the module into gameday views and result views.
  - Keep `generate_gameday_list_etag` and `generate_gameday_games_etag` importable from their
    current path. AGENTS.md and the tests reference them.
  - `_check_gameday_mutation_permission` moves verbatim (§2.5).
- **Tests first:** the ETag freshness tests already exist (keep them green). Add result-update
  branch coverage and publish-state transitions, with query counts.
- **Equivalence:** the "finalise game → scheduler signal progression" write scenario, gameday
  list/detail probes and the designer publish scenario.

### 3.4 BE4: `home/service/home_service.py`

- **Owns:**
  - `home/service/home_service.py`;
  - the new `home/service/cards/` package;
  - `home/AGENTS.md`.
- **Approach:**
  - Turn the `_*_card` builders and the `_team_context`/`_official_context`/`_staff_context`
    sections into card providers.
  - Register the providers in an ordered registry, using the same pattern as
    `gamedays/service/schedule_strategies.py`.
  - `build_context` iterates the registry, and the card order is pinned by a test.
- **Tests first:** pin the context dict for guest, team, official and staff users, with query
  counts. The current file already depends on prefetching, so the counts are the regression
  witness.
- **Equivalence:** home page HTML probes for each harness role.

### 3.5 FE1: designer `useFlowValidation.ts`

- **Owns:**
  - `gameday_designer/src/hooks/useFlowValidation.ts`;
  - the new `gameday_designer/src/hooks/validation/` (one file per rule family and a
    `registry.ts`).
- **Approach:**
  - Each of the 25 rules becomes a `ValidationRule` (an id plus a pure `run(ctx)`).
  - `useFlowValidation` keeps its signature and runs the registry in the current order, so the
    message order is pinned.
- **Tests first:** one test per rule (most exist; fill any gaps to 100% branch coverage). A
  snapshot of the full message list for the existing fixture flows proves the order.
- **Equivalence:** the `designer_gametable` journey (validation banner).

### 3.6 FE2: designer list canvas props and API seam

- **Owns:**
  - `gameday_designer/src/components/ListDesignerApp.tsx`, `ListCanvas.tsx`;
  - `gameday_designer/src/components/list/*`, `MetadataTeamPoolRow.tsx`;
  - the new `gameday_designer/src/components/list/context/`.
- **Approach:**
  - Group the 59 `ListCanvasProps` into a few typed context values (selection, editing actions,
    team pool, layout) provided by `ListDesignerApp`.
  - The `FieldSection`/`StageSection`/`GameTable`/`MetadataTeamPoolRow` props drop to 25 or
    fewer.
  - `ListDesignerApp` and `StageSection` stop importing `api/*`. Their calls go through a hook,
    for example `useDesignerActions`, that receives the API module by injection.
- **Tests first:** the existing component tests stay unchanged and green. Add a render test per
  context provider.
- **Equivalence:** the `designer_gametable` journey (cell edit, autosave `PUT`).

### 3.7 FE3: `TrackingPanelsProps`

- **Owns:**
  - `scorecard_v2/src/screens/tracking-flow/TrackingPanels.tsx`, `panels.ts`;
  - the `use*.ts` hooks in `scorecard_v2/src/screens/tracking-flow/`;
  - `scorecard_v2/src/screens/Tracking.tsx`;
  - the new `scorecard_v2/src/screens/tracking-flow/context/`.
- **Do not touch:** `logic.ts`. V3a will change it later.
- **Approach:**
  - Replace the 114-member flat props with grouped objects, one per panel (`series`, `pat`,
    `clock`, `log`, `dialogs`, `game`), each typed by its own hook's return type.
  - Pass them through one tracking context, or as grouped props.
  - Each panel reads only its own group.
- **Tests first:** `TrackingPanels.phase3.test.tsx` stays green after only a change to how the
  props are built.
- **Equivalence:** the `scorecard_v2_tracking` journey (touchdown + extra point write and undo,
  halftime, series tile, live/finished/stranded states).

### 3.8 FE4: `PlaySheet.tsx` and `PenaltySheet.tsx`

- **Owns:**
  - `scorecard_v2/src/components/sheets/PlaySheet.tsx`, `PenaltySheet.tsx`;
  - the new `scorecard_v2/src/components/sheets/play/` and `sheets/penalty/`.
- **Approach:** split per step into step components plus one state hook per sheet. Keep the
  rules for wide layout, two-step buttons and the extra-point lock exactly as they are.
- **Tests first:** pin each step's transitions and the payload it emits.
- **Equivalence:** `scorecard_v2_tracking` (the Spielzug sheet, the touchdown write).

### 3.9 FE5: `scorecard_v2/src/offline/sync.ts`

- **Owns:**
  - `scorecard_v2/src/offline/sync.ts`;
  - the new `scorecard_v2/src/offline/sync/` (queue, transport, retry/backoff, conflict).
- **Approach:**
  - `sync.ts` stays as the public facade with the same exports.
  - The device-lock header and `status === 0` ("not delivered, retry") are the two hard spots.
    Pin both before moving anything.
- **Tests first:**
  - the outbox order;
  - idempotent resubmission;
  - backoff on 429 with `retryAfterSeconds`;
  - device-lock handling on 409/423;
  - an offline → online flush.
- **Equivalence:** `scorecard_v2_tracking` and `scorecard_v2_gamesetup`. Also rerun the
  two-phone offline scenarios from
  [the offline scenarios doc](./2026-11-05-scorecard-offline-scenarios.md) by hand on the stage.

### 3.10 FE6: designer components outside the list canvas

- **Owns:**
  - `gameday_designer/src/components/{SwissStandingsPanel,GamedayMetadataAccordion}.tsx`;
  - `components/modals/**`, `components/migration/**`, `components/dashboard/**`.
- **Approach:** the same injection seam as FE2. The API calls move into hooks under
  `gameday_designer/src/hooks/api/`, and the components take data and callbacks. Coordinate the
  hook names with FE2 through the parent issue.
- **Tests first:** the existing `vi.mock` on API modules moves to mocking the hook. Behaviour
  tests stay unchanged.
- **Equivalence:** `designer_gametable` and the designer publish scenario.

### 3.11 G: N4 gates (after BE1–BE4 and FE1–FE6 are merged)

- **Owns:**
  - `scripts/check_source_size_budget.py`;
  - the new `scripts/check_props_budget.mjs` (or a `.py` script driving `tsc --listFiles`);
  - the new `scripts/check_complexity_budget.py`;
  - every app `eslint.config.mjs`;
  - `scripts/check_frontend_boundaries.py`;
  - `.circleci/*`;
  - `AGENTS.md`, `docs/topics/guides/coding-standards.md`;
  - `pyproject.toml` (radon in `test` extras).
- **Gates:**
  1. **Size budget ratchet.** A file over 900 lines may not grow. The grandfather list becomes
     an explicit allowlist file, which may only shrink.
  2. **Props budget.** No changed `*Props` type may have more than 25 top-level members. It is
     diff-scoped like the other gates and uses the TypeScript compiler API from an app's
     `node_modules`.
  3. **Complexity.** No changed function may newly reach radon grade E. radon is pinned.
  4. **ESLint.** `no-restricted-imports` for `**/api/*` inside `src/components/**`, in the
     designer and scorecard_v2. Other apps join when they are green.
- **Tests:** each checker gets its own unit tests in `scripts/tests/`, covering both the failure
  and the success branches.

---

## 4. N5: Phase 8, shared domain contract

Exit for the whole phase:

- an OpenAPI schema is committed and checked in CI;
- no hand-written API type is duplicated across apps;
- event-label literals exist only in the vocabulary module, the sport definition and tests;
- equivalence clean;
- gate G8 merged.

### 4.1 C1: OpenAPI schema

- **Owns:**
  - `pyproject.toml`, `uv.lock` (drf-spectacular);
  - `league_manager/settings/base.py` (§2.3);
  - `league_manager/urls.py` (a schema route, staff-only or dev-only);
  - the new `schema/openapi.yaml`;
  - the new `scripts/check_openapi_schema.py`;
  - `.circleci/*` (one step);
  - `scope-mapping.txt`.
- **Do not touch:** any `views.py` that N4 owns (BE1–BE3).
- **Approach:**
  - Generate the schema with `manage.py spectacular --file schema/openapi.yaml`. CI regenerates
    it and fails on any diff.
  - Fix warnings first with serializer-level hints, and with `@extend_schema` in files no N4
    stream owns.
  - List the remaining warnings for N4-owned views in the PR. They go to C1b.
- **Payloads:** no payload change; adding the route is the only new endpoint.

### 4.2 C1b: schema hints for N4-owned views (after BE2 and BE3 are merged)

- **Owns:** the new view modules created by BE2 and BE3, decorators only.
- **Exit:** the schema generates with zero warnings.

### 4.3 C2: generated TypeScript types in `ls-client` (after C1)

- **Owns:**
  - `packages/ls-client/package.json` (devDependency `openapi-typescript`, a `generate:types`
    script);
  - the new `packages/ls-client/src/generated/api.ts`;
  - `packages/ls-client/src/index.ts` (§2.3);
  - the new `scripts/check_generated_types.py`, with CI wiring.
- **Approach:**
  - Re-export friendly names: `Gameday`, `Game`, `Team`, `TeamDirectoryEntry`, `CurrentUser`.
  - CI regenerates and diffs the types, the same way as the schema.
  - The package keeps its 100% coverage threshold, so the generated file is excluded from
    coverage and the re-export module is tested.

### 4.4 C3a–e: adopt the generated types, one app per stream (after C2)

| ID | Owns | Replaces |
|---|---|---|
| C3a | `gameday_designer/src/types/api.ts`, `hooks/useCurrentUser.ts` | `Gameday`, `CurrentUser` |
| C3b | `liveticker/src/v2/types.ts` | `Gameday`, `Game`, `Team` |
| C3c | `passcheck/src/common/types.ts` | `Gameday`, `Game`, `Team` |
| C3d | `scorecard_v2/src/api/types.ts`, `api/teams.ts`, `app/load.ts` | `Gameday`, `Game`, `TeamDirectoryEntry`, `CurrentUser` |
| C3e | `share/src/lib/types.ts` | `TeamDirectoryEntry` |

- **Keep the app-local names.** Each app keeps its own type name as an alias or `Pick<>` of the
  generated type, so importers do not change.
- **When a type does not fit, stop.** If the generated type disagrees with the hand-written
  one, that is a contract finding: record it in the PR. Do not "fix" the payload. Either fix
  the serializer schema hint (with C1b's owner) or keep a documented local narrowing.
- **Verification:** `npm run verify` in the app, plus one clean frontend equivalence run.

### 4.5 V1: backend event vocabulary

- **Owns:**
  - `gameevents/sport/flag_football_5v5.json`;
  - `gameevents/service/rules.py`;
  - the new `gameevents/service/vocabulary.py`;
  - `gameevents/service/{legacy,projector}.py`;
  - `gamedays/service/{gamelog,model_wrapper,model_statistics_wrapper}.py`;
  - `gamedays/api/serializers.py`;
  - `liveticker/api/serializers.py`.
- **Approach:**
  - Add an `events` list to the sport definition. Each entry has:
    - a stable `code` (e.g. `touchdown`);
    - the persisted `wire` name, byte-identical (e.g. `"Touchdown"`);
    - a display `label`.
  - `rules._validate` checks the list: codes are unique, wire names are unique, and every
    `scoring_values` key is a wire name.
  - `vocabulary.py` exposes constants, for example `TOUCHDOWN = wire("touchdown")`.
  - Replace the literals in the owned modules with those constants.
  - The duplicated grouping chain (`gamelog.py:319`, `serializers.py:358`) becomes one helper in
    `gamedays/service/gamelog.py`.
  - `ConfigRules` returns the new key automatically. Declare it as an intended diff.
- **Tests first:** pin the serializer output of gamelog/liveticker for a game with every event
  type. Add validator tests for the new definition checks.
- **Leave alone:** `scripts/equivalence/scenarios.py` keeps its literals. It is test harness
  input.

### 4.6 V2: frontend vocabulary in `ls-client` (after V1)

- **Owns:**
  - the new `packages/ls-client/src/vocabulary.ts`, plus its generator script;
  - `packages/ls-client/src/index.ts` (§2.3).
- **Approach:**
  - Generate `vocabulary.ts` from the sport JSON: codes, wire names and labels as `const`
    objects and a union type `EventCode`.
  - A freshness check runs in CI, the same way as C2.
  - Apps that already load rules at runtime keep doing so. The generated module is for the
    compile-time switches.

### 4.7 V3a–c: adopt the vocabulary

| ID | After | Owns |
|---|---|---|
| V3a | V2, FE3, FE4 | the `"Touchdown"`-bearing files in scorecard_v2: `components/EventLog.tsx`, `components/sheets/TouchdownSheet.tsx`, `PlaySheet` step files (from FE4), `app/drive.ts`, `app/state.ts`, `api/types.ts` (event union only; coordinate with C3d), `session/events.ts`, `session/possessionUndo.ts`, `screens/tracking-flow/{usePatFlow,useSeriesTiles,panels,logic}.ts` |
| V3b | V2 | `liveticker/src/v2/eventTypes.ts` |
| V3c | V2 | `scorecard/src/components/scorecard/{AddPoints,Touchdown}.jsx` (v1, JS: import the constants only, no restructuring) |

- **Switch on codes.** The switches on display names (`EventLog.tsx`, 18 cases;
  `session/events.ts`; `app/state.ts`) switch on `EventCode` instead, and labels come from the
  vocabulary.
- **Equivalence:** the full `scorecard_v2_tracking` journey and the `liveticker` journey.
  Display text must not change.
- **Leave alone:** `hardening/*.js` scripts are test tooling.

### 4.8 G8: N5 gates (after C3a–e and V3a–c)

- **Owns:**
  - the new `scripts/check_event_literals.py` (diff-scoped; tree-wide since V3d);
  - app `eslint.config.mjs` (§2.3);
  - `AGENTS.md`;
  - `docs/topics/architecture/` (a new ADR, "Shared API contract and event vocabulary").
- **Gates:**
  1. Event wire or label literals outside the vocabulary module, the sport JSON and tests fail
     the gate.
  2. ESLint `no-restricted-syntax` for a hand-written `interface Gameday|Game|Team` in app
     `src/`.
  3. The schema and type freshness checks from C1/C2 are listed in the AGENTS.md checklist.

---

## 5. Decisions (proposed defaults)

| # | Decision | Proposed default |
|---|---|---|
| D1 | Props budget threshold | 25 top-level members (the scan's number); diff-scoped |
| D2 | Complexity gate | radon pinned in `test` extras; "no changed function newly at grade E"; diff-scoped |
| D3 | Schema location / tool | `schema/openapi.yaml`, drf-spectacular, the schema route staff-only |
| D4 | TS generator | `openapi-typescript`, output committed in `packages/ls-client/src/generated/` |
| D5 | Vocabulary source | The sport definition JSON (already loaded, validated and served). No new model or migration. |
| D6 | scorecard v1 in V3 | Yes, constants only (V3c). Skip it if v1 is retired first. |
| D7 | Equivalence cadence | Per PR head, through the coordinator's FIFO queue (§2.6). A wave-level batch run is acceptable for C3*/G/G8, which make no runtime change. |
| D8 | Who coordinates | The user, or a laptop agent the user names: the only role that can run stage operations |

---

## 6. Risks and rollback

| Risk | Mitigation | Rollback |
|---|---|---|
| Parallel rebases collide | File ownership, append-only shared files, rerere | Revert the PR; the other streams are unaffected |
| Stage queue becomes the bottleneck | Waves let types-only streams batch (D7). Characterization tests catch most regressions before the stage. | — |
| Generated types disagree with the real payloads | C3 records the mismatch and never changes the payload | Keep a local narrowing |
| A wire name changes by accident | The V1 validator pins wire names, and the serializer snapshots are pinned before the change | Revert V1 |
| The offline sync split breaks retry semantics | `status === 0` and the device header are pinned first; manual two-phone run on the stage | Revert FE5 (the facade keeps the import paths stable) |
| An RBAC PR lands mid-split | §2.5: predicates move verbatim, so RBAC rebases onto a moved-but-identical function | — |

---

## 7. Size and effort

| Stream | Size | Stream | Size |
|---|---|---|---|
| BE1 | M | C1 | S–M |
| BE2 | S–M | C1b | S |
| BE3 | M | C2 | S |
| BE4 | S–M | C3a–e | S each |
| FE1 | S–M | V1 | M |
| FE2 | M | V2 | S |
| FE3 | M | V3a | M |
| FE4 | M | V3b, V3c | S each |
| FE5 | M | G8 | S |
| FE6 | S–M | | |
| G | M | | |

With four to six agents in parallel, wave A takes about 2–3 weeks. Waves B and C take 1–2 weeks
more, mostly limited by the stage queue and by review.

---

## 8. Agent brief (copy for each stream)

```text
You implement stream <ID> of docs/topics/planning/current/2026-12-03-phase3b-phase8-parallel-plan.md.
Read §2 (rules for parallel work) and your stream's section; read the module AGENTS.md of every
module you touch. Claim the stream on the parent issue (#<N4|N5 issue>) with "claiming <ID>".

- Branch from origin/master as <n4|n5>-<id>-<layer>; gh stack, PRs ready for review, signed commits.
- Edit only the files your section lists under "Owns" (plus new files under the paths it names and
  their tests). Need anything else -> stop and ask on the parent issue.
- Commit A: characterization tests (incl. query counts). Commit B: the move; tests unchanged.
- Run the full §2.7 checklist. Equivalence: write the PENDING section naming your probes/journeys;
  the coordinator runs the stage (you cannot reach it).
- Never merge. Never change behaviour, payloads, schema or permission logic.
- Done = PRs green, equivalence posted clean, parent-issue checkbox ticked by the coordinator.
```

---

## 9. Parent issue drafts (filed after approval)

### N4: Architecture remediation Phase 3b: second split wave

```markdown
## Goal
Split the large modules Phase 3 did not name, orchestration-only, no UX change; close the gates
Phase 5 deferred (props budget, complexity, components-without-api, size ratchet).

Plan: docs/topics/planning/current/2026-12-03-phase3b-phase8-parallel-plan.md §3

## Streams (claim with a comment "claiming <ID>")
- [ ] BE1 officials/selfservice.py -> package (identity / policy / navigation / views)
- [ ] BE2 gameday_designer/views.py (template actions -> service, Swiss views split)
- [ ] BE3 gamedays/api/views.py (result update + publish -> services)
- [ ] BE4 home/service/home_service.py -> card provider registry
- [ ] FE1 useFlowValidation.ts -> rule registry
- [ ] FE2 designer list canvas props <= 25 + API seam
- [ ] FE3 TrackingPanelsProps (114) -> grouped
- [ ] FE4 PlaySheet / PenaltySheet split
- [ ] FE5 scorecard_v2 offline/sync.ts split
- [ ] FE6 designer components off direct api imports
- [ ] G gates: size ratchet, props budget, radon E, components-no-api ESLint (after all above)

## Exit criteria
- [ ] No orchestration file > 900 lines and no props type > 25 members in the named modules
- [ ] 100% branch coverage on moved code (two-commit extraction)
- [ ] Equivalence clean per PR (backend probes + frontend journeys)
- [ ] Gates from G green in CI
```

### N5: Architecture remediation Phase 8: shared domain contract

```markdown
## Goal
One API contract and one event vocabulary for the backend and every frontend.

Plan: docs/topics/planning/current/2026-12-03-phase3b-phase8-parallel-plan.md §4

## Streams (claim with a comment "claiming <ID>")
- [ ] C1 OpenAPI schema (drf-spectacular), committed + CI diff check
- [ ] C1b schema hints for N4-owned views (after N4 BE2/BE3)
- [ ] C2 generated TS types in ls-client (after C1)
- [ ] C3a designer / C3b liveticker / C3c passcheck / C3d scorecard_v2 / C3e share adopt generated types (after C2)
- [ ] V1 event vocabulary in the sport definition; backend literals replaced; grouping chain de-duplicated
- [ ] V2 generated vocabulary in ls-client (after V1)
- [ ] V3a scorecard_v2 (after V2 + N4 FE3/FE4) / V3b liveticker v2 / V3c scorecard v1 switch on codes
- [ ] G8 gates: event-literal check, no hand-written API types, ADR (after all above)

## Exit criteria
- [ ] Schema + generated types checked in CI; no duplicate hand-written API type
- [ ] Event-label literals only in the vocabulary module, sport JSON and tests
- [ ] Wire names byte-identical (no data change); equivalence clean
```

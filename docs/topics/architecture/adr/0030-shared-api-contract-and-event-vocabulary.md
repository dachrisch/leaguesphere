# [0030] Shared API contract and event vocabulary

## Status

**Accepted 2026-12-04** (Phase 8, N5; plan approved in #2725,
`docs/topics/planning/current/2026-12-03-phase3b-phase8-parallel-plan.md` §4).
Tracking issue: #2730. Implemented by C1/C1b/C2 (contract), C3a–e (adoption),
V1/V2 (vocabulary), V3a–c (adoption) and gated by G8.

## Context

Before Phase 8 every frontend described the backend's payloads with its own
hand-written TypeScript types, and the backend and five frontends each spelled
the event names (`"Touchdown"`, `"Strafe"`, `"First Down"`, …) as string
literals. The names are stored data: `TeamLog.event` persists them, so a typo
or a drifted copy is a data bug, not a display bug. Nothing tied the copies
together; the scorecard_v2 log alone switched on 18 event-name literals.

## Decision

### One API contract

- **The OpenAPI schema is the contract.** `drf-spectacular` generates
  `schema/openapi.yaml` from the views and serializers (C1); the schema hints
  for the split views landed with C1b, so it generates with zero warnings.
  CI regenerates it and fails on any diff (`scripts/check_openapi_schema.py`).
- **The TypeScript types are generated from it.** `openapi-typescript` writes
  `packages/ls-client/src/generated/api.d.ts`; `src/api-types.ts` exports the
  friendly names the apps use (`Gameday`, `GamedayList`, `Gameinfo`,
  `GameLog`, `Team`, `TeamDirectoryEntry`, `User`, `CurrentUser`). CI
  regenerates and diffs them (`scripts/check_generated_types.py`).
- **Apps alias or narrow, never re-declare.** An app keeps its local type name
  as an alias or `Pick<>` of the generated type, so importers do not change.
- **A payload that differs is a contract finding.** It is recorded on the PR
  and either fixed with a schema hint or kept as a documented local shape; the
  payload is never bent to fit. The findings so far: the designer's
  `CurrentUser` (config payload), liveticker's and passcheck's `Team` (feed
  envelope, roster response), the `Game` rows of liveticker, passcheck and
  scorecard_v2 (no generated component), and scorecard_v2's `GameLog` (the
  generated one types `events`/`home`/`away` as `unknown`).

### One event vocabulary

- **The sport definition owns the names.** `gameevents/sport/*.json` lists
  every event once: a stable `code` (`touchdown`), the persisted `wire` name
  (`"Touchdown"`, byte-identical to the stored data) and the display `label`.
  `rules._validate` rejects duplicate codes or wire names and scoring keys that
  are not wire names (V1).
- **The backend reads `gameevents/service/vocabulary.py`** (V1).
- **The frontends read `ls-client`'s generated `vocabulary.ts`**: `EVENTS`,
  `EventCode`, `wireOf`, `labelOf` (V2). CI regenerates it from the sport JSON
  and fails on drift (`scripts/check_generated_vocabulary.py`). Apps that load
  the rules at runtime keep doing so; the module serves compile-time switches.
- **Switch on codes, store wires, show labels** (V3a–c). scorecard_v2 reads
  the vocabulary through `src/app/vocabulary.ts` (`WIRE`, `LABEL`, `codeOf`);
  its log switches on `codeOf(row.event)`.
- **Wire names never change by refactoring.** Each adoption PR pinned today's
  payloads and labels first and passed them unchanged.

### Gates (G8)

- `scripts/check_event_literals.py` (always-on, tree-wide): no app source
  file (Python, JS/TS, the quoted strings of Django templates) may hold a
  string literal equal to a vocabulary wire name or label outside the
  vocabulary modules, the sport JSON, tests (by directory or by file name,
  Django's `tests.py` included), migrations and test tooling. A literal that is not the event takes a reasoned
  `event-literal: allow -- <reason>` pragma. G8 shipped it diff-scoped; V3d
  replaced the pre-existing literals (gamedays services, the write guard, the
  match report, scorecard v1) and switched it to the whole tree, so the exit
  criterion is enforced rather than only kept from growing.
- ESLint (`packages/ls-client/eslint/apiTypes.mjs`, in every TypeScript app):
  `no-restricted-syntax` rejects an `interface` or an object `type` under a
  generated API type name in `src/`. The names are read from `api-types.ts`.
  A contract finding disables the line with its reason.
  `scripts/check_frontend_boundaries.py` fails a config that drops the block.
- The schema, type and vocabulary freshness checks are listed in the AGENTS.md
  verification checklist.

## Consequences

- A payload change ships its schema and type update in the same PR, or CI is
  red; a new event is one sport-definition entry plus the regenerated module.
- The event-literal gate is tree-wide. While it was diff-scoped (G8), the
  literals that predated it stayed: the backend `gamedays`/`matchreport`
  helpers outside V1's modules and the scorecard v1 components outside V3c's
  two files. Stream V3d on #2730 pinned and replaced them, then made the gate
  tree-wide. No allowlist grandfathers anything; the one remaining literal
  (the match report's "Strafe" column heading) carries a reasoned pragma.
- JSX text is not a string literal; the gate does not see it. scorecard_v2's
  event tiles read `LABEL.*` by convention. Four JSX texts still spell a
  label: the result screen's title `Spiel beendet`
  (`scorecard_v2/src/screens/Result.tsx`, a screen title, not the row) and
  the sheet headings `Touchdown {teamName}` (`TouchdownSheet.tsx`),
  `Turnover {teamName}` (`SeriesSheet.tsx`) and scorecard v1's
  `Auszeit {teamName}` (`Timeout.jsx`).
- Adding an event to a sport definition can turn the gate red in files the
  change does not touch, wherever a literal already equals the new wire name
  or label: read it from the vocabulary there, or give it the pragma.
- Equivalence for every stream was accepted as PENDING (merge on green CI) and
  runs on the shared agent stage.

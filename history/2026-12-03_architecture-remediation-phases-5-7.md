# Architecture remediation, Phase 5 and scan follow-ups Q, 6, 7 (2026-12-03)

Outcome record for the [architecture remediation roadmap](../docs/topics/planning/current/2026-11-25-architecture-remediation-roadmap.md).
It continues [the Phases 0–4 record](./2026-11-30_architecture-remediation-phases-0-4.md).
The Phase 5 plan is archived under [docs/topics/planning/history/](../docs/topics/planning/history/).

## What shipped

| Phase | Issue | Outcome on master |
|---|---|---|
| Q | #2624 | Correctness quick wins from the 2026-11-28 scan (N1): passcheck validator and `Form.save` contracts; `RegisterAPI` staff-only (`accounts/api.py`) with `accounts` tests; scorecard v1 no longer imports test data in production code |
| 6 | #2625 | Acyclic app graph (N2): the `core` kernel was split from `league_manager`; `gamedays.api.write_guards` is the public API that replaced the `gameevents` → private-helper `getattr` reach-back; the `officials` → `matchreport` edge was cut via a provider port; `.importlinter` layer contracts run in `scope_coverage` |
| 7 | #2626 | Designer canvas moved home (N3): canvas progression, validation, publish, auto-assign and score sync live in `gameday_designer/service/`, called through hooks; the `GamedayDesignerState` model stays in `gamedays` (no migration) |
| 5 | #2541 | Diff-scoped query-assertion gate; one shared `trackEvent` in `ls-client`; docs and ADRs refreshed, numbered and indexed; `npm run verify` per app; frontend import-boundary rules; 900-line source size budget; dead GitHub workflows deleted |

## Decisions that shaped it

- **Global query gate deferred (2026-12-02).** The measured backlog is 2,165 DB-touching tests
  without an assertion. The diff-scoped gate is the shipped enforcement. Global mode returns
  only on a zero-backlog trigger, not a date; see
  [the inventory](../docs/topics/testing/query-assertion-inventory.md).
- **Phase 5 shipped only the gates that were already green.** These need refactors first, so
  they were deferred to N4 (Phase 3b):
  - "components may not import `api/*`";
  - the props budget;
  - the radon-grade rule.
- **The two schema-level cross-app foreign keys stay.** They are documented string references,
  per roadmap decision 2.

## Still open

- **N4, Phase 3b (second split wave)** and **N5, Phase 8 (shared API contract and event
  vocabulary).** Both are re-measured and cut into parallel, file-owned workstreams in
  [the Phase 3b / Phase 8 plan](../docs/topics/planning/current/2026-12-03-phase3b-phase8-parallel-plan.md).
  Their parent issues are drafted there and are not yet filed.
- **RBAC (#2594)** is planned in its own PR (#2601).

# Completed plans

Active plans live in [`../current/`](../current/). When a plan is finished, move it here from
`current/` and add a one-line **Status** at the top. Substantial outcomes are also recorded as a
dated report in the repository-level [`history/`](../../../../history/) directory.

## Archived

### Architecture remediation (Phases 0–5, merged 2026-11-30 – 2026-12-02)

- [Phase 0 implementation plan](./2026-11-25-phase0-plan.md) — boundary check, equivalence harness, black baseline (#2536)
- [Phase 1 implementation plan](./2026-11-25-phase1-plan.md) — inverted consumer imports, branch-coverage gate (#2537)
- [Phase 2 implementation plan](./2026-11-25-phase2-plan.md) — event-store cutover (#2538)
- [Phase 2 accepted legacy set](./2026-11-25-phase2-legacy-acceptance.md) — measured 6,369-game legacy set, no backfill
- [Phase 2 flag-ON report](./2026-11-25-phase2-flag-on-report.md) — cand-only flag comparison on servyy-test
- [Phase 3 implementation plan](./2026-11-25-phase3-plan.md) — orchestration-only module splits (#2539)
- [Phase 4 implementation plan](./2026-11-25-phase4-plan.md) — shared frontend client, legacy-client removal (#2540)
- [Phase 5 implementation plan](./2026-11-25-phase5-plan.md) — enforcement and docs; global query gate deferred (#2541)

The scan follow-ups Q, 6 and 7 (#2624–#2626) and the later N4/N5 work
(N4 gates tracked in #2729) were delivered from the
[SOLID scan](./2026-11-28-solid-architecture-scan.md) and the
[Phase 3b / Phase 8 plan](./2026-12-03-phase3b-phase8-parallel-plan.md).

### Completed 2026-12-30

- [Snapshot as the only public API](./2026-10-04-snapshot-only-public-api.md)
- [Help videos and howtos](./2026-10-13-help-videos-and-howtos-plan.md)
- [League and results help videos](./2026-10-15-league-and-results-help-videos-plan.md)
- [Scorecard v2](./2026-10-26-scorecard-v2.md)
- [Scorecard event architecture](./2026-10-28-scorecard-event-architecture.md) and [slice 1 plan](./2026-10-28-scorecard-events-slice1-plan.md)
- [Scorecard v2 offline scenarios](./2026-11-05-scorecard-offline-scenarios.md)
- [Scorecard rules validation](./2026-11-05-scorecard-rules-validation.md)
- [Scorecard field test 9316](./2026-11-08-scorecard-field-test-9316.md)
- [Architecture remediation roadmap](./2026-11-25-architecture-remediation-roadmap.md), [SOLID scan](./2026-11-28-solid-architecture-scan.md) and [Phase 3b/8 plan](./2026-12-03-phase3b-phase8-parallel-plan.md)
- [i18n string extraction](./2026-12-11-i18n-string-extraction.md) and [detailed implementation plan](./2026-12-11-i18n-detailed-implementation-plan.md)
- [Match report sheets design](./2026-12-12-match-report-sheets-design.md), [plan](./2026-12-12-match-report-sheets-plan.md), [BSO gap analysis](./2026-12-13-match-report-bso-gap-analysis.md), [conduct jersey plan](./2026-12-13-match-report-unv-jersey-plan.md), [BSO existing data plan](./2026-12-13-match-report-bso-existing-data-plan.md) and [PR feedback plan](./2026-12-13-match-report-pr-feedback-plan.md)
- [Moodle license course sign-ups design](./2026-12-14-moodle-course-sync-design.md) and [plan](./2026-12-14-moodle-course-sync-plan.md)
- [Fan app plan](./2026-12-16-fan-app-implementation-plan.md)
- [Association list links](./2026-12-18-association-list-links.md)
- [League dashboard design](./2026-12-22-league-dashboard-design.md) and [plan](./2026-12-22-league-dashboard-plan.md)
- [Shared worktree environment](./2026-12-23-shared-worktree-env.md)

Older, non-canonical plan trees (`docs/plans/` and `docs/superpowers/`) were removed in
November 2026 after their work shipped.

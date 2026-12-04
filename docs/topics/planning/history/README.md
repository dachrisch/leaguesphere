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

The scan follow-ups Q, 6 and 7 (#2624–#2626) were delivered from the
[SOLID scan](../current/2026-11-28-solid-architecture-scan.md) drafts without a separate plan file.

Older, non-canonical plan trees (`docs/plans/` and `docs/superpowers/`) were removed in
November 2026 after their work shipped.

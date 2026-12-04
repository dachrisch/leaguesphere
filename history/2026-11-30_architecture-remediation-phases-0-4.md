# Architecture remediation, Phases 0–4 (2026-11-30)

Outcome record for the [architecture remediation roadmap](../docs/topics/planning/current/2026-11-25-architecture-remediation-roadmap.md).
Phases 0–4 are merged; Phase 5 (Enforcement & docs, #2541) remains open. The detailed plans and
Phase 2 records are archived under
[docs/topics/planning/history/](../docs/topics/planning/history/).

## What shipped

| Phase | Issue | Outcome |
|---|---|---|
| 0a | #2536 | Import-boundary check over `gamedays`, generated allowlist, CI wiring |
| 0c | #2536 | Behaviour-equivalence harness: probe manifest, JSON/HTML diff, write scenarios, noise floor, redacted reports |
| 0b | #2536 | One mechanical `black` reformat, `.git-blame-ignore-revs`, `black --check .` gate |
| 1 | #2537 | `gamedays` owns hooks/registries; the five consumer imports are gone; the two cross-app FKs are documented |
| 2 | #2538 | Event store is truth for v2; reconciliation clean; the 6,369-game legacy set is explicitly accepted with no backfill |
| 3 | #2539 | Orchestration-only extraction of the named backend views and frontend screens, no UX change |
| 4 | #2540 | `packages/ls-client`: one typed fetch client, one error type, canonical `token` key; all seven apps migrated, legacy clients removed (#2629–#2638) and the designer leftovers cleaned up in #2671 |

## Decisions that shaped it

- The equivalence step (0c) preceded every refactor; each phase shipped with noise-floor-first,
  zero-diff reports on the stack PRs.
- `gameevents` is the one allowed `gamedays` dependency; the other consumer apps are forbidden
  from `gamedays`.
- Frontend packaging uses a `file:` dependency on source TypeScript, not npm workspaces.
- The canonical token key is `token`. The `authToken` dual-read was a temporary safety net only
  and was removed after the demo soak (#2638, #2671).
- Scorecard v1/v2 and liveticker v1/v2 were deliberately not merged; visual redesign was out of
  scope.

## Follow-ups found in the Phase 4 soak

- `seed_scorecard_demo` created no `EligibilityRule`, so passcheck returned a domain 404 for every
  demo team — fixed in #2671.
- A blank `maximum_player_strength` / `max_subs_in_other_leagues` made the validator compare
  `None < 0` and answer 500 — fixed in #2671.
- The Layer 10 PR over-claimed: the designer kept both `.legacy` clients and switches — removed
  in #2671.

## Verification

Every phase merged with the required `full_gate`, `scope_coverage` and `check_version_sequence`
contexts green and an equivalence report attached. Phase 4 additionally ran a functional demo
soak (one complete gameday: on-field scoring, liveticker, journey, passcheck, designer, share)
with the session / `token` / `authToken` auth matrix; the evidence document is a private DocStash
preview (`jv2t8v`) and the confirmation is on #2638.

## Still open

- Phase 5 (#2541): query-assertion gate, docs/ADR refresh, per-app verify command, GHA audit —
  since shipped; see [the Phases 5–7 record](./2026-12-03_architecture-remediation-phases-5-7.md).
- The `history/` plan archive now follows the planning README's move-to-`history/` rule; the old
  "delete the plan file" note in this directory's README was retired.

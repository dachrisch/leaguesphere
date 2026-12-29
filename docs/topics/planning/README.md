# Planning & Roadmap

Project plans, tracks, and roadmap documentation.

## Quick Links

### Active Plans
See [current/](./current/) for active planning work.

- [2026-12-29 Notification Center & Pluggable Email](./current/2026-12-29-notifications-plan.md): in-app notification center plus a pluggable email channel; maintenance notifications for permissions, roster and admin-action events, with Resend SMTP in prod. Proposed.
- [2026-12-25 Scorecard v2 — Shared App Bar](./current/2026-12-25-scorecard-v2-shared-app-bar-plan.md): v2 adopts the site header's stylesheet and menu catalogue while keeping its own theme choice, offline shell and logout; the account menu gains username, email and "Mein Bereich" on the site and in v2. Implemented; stage check open.
- [2026-12-22 League Dashboard — Design](./current/2026-12-22-league-dashboard-design.md): the league page becomes a dashboard and the statistics page is rebuilt.
- [2026-12-22 League Dashboard — Implementation Plan](./current/2026-12-22-league-dashboard-plan.md): eight tasks, one issue and one stacked PR each.
- [2026-12-18 Association List Links, Summary and Search](./current/2026-12-18-association-list-links.md): feedback on #3085 — link officials and teams on the Landesverband list, explain licence level F4, add summary numbers and a table search.
- [2026-12-14 Moodle License Course Sign-ups — Design](./current/2026-12-14-moodle-course-sync-design.md): staff sync one year's sign-ups from Moodle (read-only) and see them, with course dates, on the Landesverband officials list and its download.
- [2026-12-14 Moodle License Course Sign-ups — Implementation Plan](./current/2026-12-14-moodle-course-sync-plan.md): two PRs in seven tasks (sync, then list column and CSV), with a check against offd.de before release.
- [2026-09-25 App Review: Remediation Plan](./current/2026-09-25-app-review-remediation-plan.md): security, reliability, caching and hygiene fixes from the full-app code review
- [2026-10-04 Snapshot as the only public API](./current/2026-10-04-snapshot-only-public-api.md): implemented; public contract on `/api/snapshot/` (teams, standings, live includes, CORS, per-scope rebuild control); all other `/api/` endpoints internal
- [2026-10-13 In-App Help Section](./current/2026-10-13-in-app-help-section-design.md): design for the first in-app help, Markdown topics rendered server-side, bilingual-ready
- [2026-10-13 Help Videos & Howtos](./current/2026-10-13-help-videos-and-howtos-plan.md): walkthrough videos for the headline 2026 features, wired into the in-app help topics
- [2026-10-15 League Management & Result Recording Help Videos](./current/2026-10-15-league-and-results-help-videos-plan.md): three new help topics + walkthrough videos for running a gameday, recording results, and reading officials stats
- [2026-10-26 Scorecard v2](./current/2026-10-26-scorecard-v2.md): offline-capable field app at `/scorecard/v2/` (PWA + IndexedDB outbox, idempotent writes, device lock) while `/scorecard/` stays untouched
- [2026-10-27 LeagueSphere v5 Sync — Intake](./current/2026-10-27-leaguesphere-v5-sync.md): projects and open threads from the call with Christoph (offd/Moodle migration, Scorecard v2/v3, event sourcing, Game Day coexistence, Passcheck API); intake only, roadmap deferred
- [2026-10-27 Scorecard — Ideas & Findings](./current/2026-10-27-scorecard-ideas.md): every scorecard idea from that call in one place (v2 review findings, person matching, clock confirmations, sport templates, event sourcing, v3 capture, input UX, integrations)
- [2026-10-27 Scorecard — Feature Plan & Status](./current/2026-10-27-scorecard-feature-plan.md): those ideas as one tracked row each (ID, layer, status); all of them are to be added, the delivery layers ship bottom-up
- [2026-10-27 Scorecard — Layer Plan](./current/2026-10-27-scorecard-layers-plan.md): the concrete stack (L2 logos → L3 crew labels → L4 period templates → L5 start confirmation) with per-layer specs, acceptance and the subagent protocol
- [2026-11-05 Scorecard — Rules Validation](./current/2026-11-05-scorecard-rules-validation.md): IFAF 2023 against the field app (9 defects, 5 kept simplifications), the `flag_football_5v5` rule definition as data, the `gh stack` layer chain R0–R15 and the 2026-11-05 meeting cross-check
- [2026-11-08 Scorecard — Field Test 9316](./current/2026-11-08-scorecard-field-test-9316.md): an operator's first-half feedback triaged against the code (series engine, try state, play wizard, board layout, timeout/half-time dialogs) as layers L1–L6, with the implementation status and the resolved decisions
- [2026-11-25 Architecture Remediation Roadmap](./current/2026-11-25-architecture-remediation-roadmap.md): the living roadmap. Five-issue ranking, phase order (0–5, then Q/6/7, then 3b ∥ 8), equivalence step, delivery workflow and all 18 user decisions. Phases 0–7 shipped.
- [2026-11-28 SOLID and Architecture Scan](./current/2026-11-28-solid-architecture-scan.md): post-Phase-3 scan of backend and frontends with evidence and severity. N1–N3 shipped as #2624–#2626; N4/N5 are planned in the Phase 3b/8 plan.
- [2026-12-03 Phase 3b (N4) and Phase 8 (N5): parallel plan](./current/2026-12-03-phase3b-phase8-parallel-plan.md): second split wave and shared API contract / event vocabulary, cut into file-owned workstreams that several agents can run in parallel, with waves, a shared stage queue, decisions and parent-issue drafts. Proposed.
- [2026-11-27 Fresh Multi-Tenant RBAC — Requirements & Plan](./current/2026-11-27-multi-tenant-rbac-requirements-and-plan.md): start-fresh requirements (R1–R64), 9 decisions (3 settled), target architecture, 8-phase (P0–P7) delivery, isolation test strategy and the `is_staff` write→view→deprecate ladder
- [2026-12-01 Multi-Tenant RBAC — Implementation Plan (v2, 2026-12-05)](./current/2026-12-01-multi-tenant-rbac-implementation-plan.md): decisions D2–D15, 45 PRs in phases R0–R7 (write authority and league self-administration first, non-public visibility after), the first five PRs specified, R1–R66 traceability and code drift on `8d1e28b1a`
- [2026-12-05 Multi-Tenant RBAC — Plan Review](./current/2026-12-05-multi-tenant-rbac-plan-review.md): verdict and findings on the requirements, business design and v1 plan (security, #2641 gaps, over-engineering, contradictions, untestable requirements) and the decisions to settle
- [2026-12-01 Multi-Tenant RBAC — Business Design](./current/2026-12-01-multi-tenant-rbac-business-design.md): the five roles, who may do what, rules for special cases, decisions in business terms and what users notice in each rollout stage
- [2026-12-08 Multi-Tenant RBAC — Regression Check](./current/2026-12-08-multi-tenant-rbac-regression-check.md): today's working functions checked against the plan; the eight losses decided as D35–D42
- [2026-12-08 Multi-Tenant RBAC — Overview](./current/2026-12-08-multi-tenant-rbac-overview.md): the plan on one page — phases, roles, every decision and the pre-checks
- [2026-12-08 Multi-Tenant RBAC — Agent Execution Plan](./current/2026-12-08-multi-tenant-rbac-agent-execution-plan.md): the 52 PRs in 17 file-owned lanes, run by up to three worker sessions that own their PRs, with one coordinator that stacks them; waves, shared-file rules, stage queue, the #2594 checklist, worker brief
- [2026-12-11 i18n String Extraction](./current/2026-12-11-i18n-string-extraction.md): master plan for extracting every user-facing string (German source, English first target) across the Django backend and all frontends, with the shared `ls-i18n` package, the `django_language` cookie as the single language source, visibility gates and the RBAC cross-conflict marks
- [2026-12-11 i18n Detailed Implementation Plan](./current/2026-12-11-i18n-detailed-implementation-plan.md): every phase expanded into PR-sized tasks with exact files, RED→GREEN steps, verification commands, test paths and exit criteria, ready for subagent execution
- [2026-12-16 Fan App — User & Feature Plan](./current/2026-12-16-fan-app-implementation-plan.md): weeks 1–4 counter-minimum vs Ticker, organized by user gains and five features (installable ticker, team follow + Web Push alerts, team/league ICS feeds, jersey-only result cards + OG, gameday cancellation notice) with each feature split into implementable parts, estimates, lane order and acceptance gates (checking with sparring)

- [2026-12-01 Roster Management](./current/2026-12-01-roster-management-plan.md): season-scoped rosters with guided carry-over, staff-approved transfers with on-the-fly Wechselsperren (§59/§60a/§60b), historicized player data, pass-number approval, Sidelinepässe and passcheck enforcement; Phase 11 adds the Spielberichtsbogen A/2/J markers (#3035). One stack layer per phase.
- [2026-12-12 Match Report Sheets — Design](./current/2026-12-12-match-report-sheets-design.md): Spieltagsbericht page, one Spielberichtsbogen sub page per game in the style of the AFVD sheet, and A4 print views saved as PDF from the browser
- [2026-12-12 Match Report Sheets — Plan](./current/2026-12-12-match-report-sheets-plan.md): five tasks: report data service, rosters and passchecks, screen pages, print views, docs and gates
- [2026-12-13 Match Report Sheets — BSO Gap Analysis](./current/2026-12-13-match-report-bso-gap-analysis.md): what the sheets still lack against the Flag-BSO 2026, split into existing data, blank print fields and new data
- [2026-12-13 Match Report — Conduct Jersey Numbers, Fix Plan](./current/2026-12-13-match-report-unv-jersey-plan.md): show the numbers of unsportsmanlike conduct calls from scorecard v2
- [2026-12-13 Match Report — BSO Existing Data Plan](./current/2026-12-13-match-report-bso-existing-data-plan.md): penalty totals, half-time scores, pass check entries and ejections
- [2026-12-13 Match Report — PR Feedback Plan](./current/2026-12-13-match-report-pr-feedback-plan.md): review findings of #3004 and the items still open before merge

### Completed Plans
Phases 0–5 of the architecture remediation are merged (2026-12-02). Their plans and records are archived in [history/](./history/):

- [Phase 0 Implementation Plan](./history/2026-11-25-phase0-plan.md): boundary check, equivalence harness and black baseline (#2536)
- [Phase 1 Implementation Plan](./history/2026-11-25-phase1-plan.md): inverted consumer imports and the branch-coverage gate (#2537)
- [Phase 2 Implementation Plan](./history/2026-11-25-phase2-plan.md): event-store cutover (#2538)
- [Phase 2 Accepted Legacy Set](./history/2026-11-25-phase2-legacy-acceptance.md): the measured 6,369-game legacy set and no-backfill statement
- [Phase 2 Flag-ON Report](./history/2026-11-25-phase2-flag-on-report.md): cand-only flag comparison on servyy-test
- [Phase 3 Implementation Plan](./history/2026-11-25-phase3-plan.md): orchestration-only module splits (#2539)
- [Phase 4 Implementation Plan](./history/2026-11-25-phase4-plan.md): shared frontend client and legacy-client removal (#2540)
- [Phase 5 Implementation Plan](./history/2026-11-25-phase5-plan.md): diff-scoped query gate, shared `trackEvent`, docs/ADR refresh, `npm run verify`, ESLint boundaries, size budget, GHA cleanup (#2541); global query gate deferred

- [2026-02-25 Multi-Tenant RBAC Thesis Implementation Proposal](./history/2026-02-25-multi-tenant-rbac-thesis-implementation-proposal.md): LeagueSphere's response to Niklas Just's bachelor thesis — middleware-based tenant isolation for the shared-schema multi-tenant model

## Overview

This directory tracks project plans and completed work. Plans use YYYY-MM-DD-name.md naming.

When a plan is complete, move it from `current/` to `history/`.
- [2026-10-28 Scorecard — Event Architecture](./current/2026-10-28-scorecard-event-architecture.md): recording separated from meaning — the app appends sport-neutral events, the server owns the store, the projection and the channels; slice 1 = event store + projection feed + liveticker
- [2026-11-05 Scorecard v2 Offline Scenarios](./current/2026-11-05-scorecard-offline-scenarios.md): two real phones, offline queues, hard kills, take-over and late returns — what the app does today, and the evidence for the Q4 take-over decision

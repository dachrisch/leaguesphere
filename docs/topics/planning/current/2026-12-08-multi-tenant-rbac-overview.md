# Multi-tenant RBAC: the plan on one page

| | |
|---|---|
| **Status** | Every decision confirmed (last ones 2026-12-12); nothing open |
| **Date** | 2026-12-08 |
| **Extract of** | [Implementation plan v2](./2026-12-01-multi-tenant-rbac-implementation-plan.md), [requirements](./2026-11-27-multi-tenant-rbac-requirements-and-plan.md) §4, [business design](./2026-12-01-multi-tenant-rbac-business-design.md), [plan review](./2026-12-05-multi-tenant-rbac-plan-review.md), [regression check](./2026-12-08-multi-tenant-rbac-regression-check.md). If this page and those docs disagree, the docs win |

## Build it all switched off, then switch every league on at once

Today one "staff" switch gives full rights in all 13 leagues. The plan gives each league its own
admins, team managers and scorekeepers, with personal logins. Everything is built first while every
league keeps working as today; then, after a pre-season rehearsal on the stage (D55), every league is switched over
on the same day (D33). 56 decisions are confirmed, eight of them to keep what works today
(D35–D42). **55 small PRs, then one switch for all leagues; no open questions.**

## The route

| Phase | PRs | What it delivers | Who notices |
|---|---|---|---|
| **R0** Live fixes | 7 | Close the open draft, roster, gameday-create and referee-signup holes; model coverage check; load-test baseline | Fans no longer see drafts |
| **R1** Foundation | 8 | Grants, the permission check, the "my permissions" API and the per-league switch, all *off* | Nobody |
| **R2** Data and tools | 6 | Duplicate cleanup, referee and player links, role-list loader, silent comparison | Nobody |
| **R3** Editing rules | 9 | Gamedays, results, scoring, rosters, referees and templates wired to the new rules, switched *off* | Nobody |
| **R4** Self-administration | 8 | Role management, invitation links, access requests (also without a refusal), team join links with QR code, league settings area; the Django admin needs a platform grant | Nobody |
| **R5** Internal data | 5 | Drafts, rosters, pass checks, referees' data and private templates by role, switched *off* | Nobody |
| **R6** Switcher and menus | 7 | League switcher, menus by permission, "Request access" button (also on the gameday screens), the offline scorecard shows refused entries | Nobody |
| **Go-live** One switch, all leagues | — | Pre-checks → load every league's roles → a pre-season rehearsal on the stage → everything *on* before the first gameday, same day, invitations included (no early league, Q26) → team accounts off per league, between seasons | League admins, team managers, scorekeepers, referees |
| **R7** Old switch removed | 5 | After the go-live: old rules deleted, security audit, league export, 3-league load test | Nobody |

**Merge points.** PRs are merged once per wave (W0–W7), with no visible change, except at six points:
- the R0 live fixes, merged together;
- the pre-season rehearsal on the stage, once R0–R6 is complete (D55);
- the go-live switch;
- retiring team accounts, per league;
- R7-1 and R7-2 together, after which a league can no longer be switched back;
- dropping the old tables.

The list is in the
[agent execution plan §4.1](./2026-12-08-multi-tenant-rbac-agent-execution-plan.md#41-merge-points).

**Gate before the go-live (D55):** a pre-season rehearsal on the stage with 0 wrongly widened rights in every league, and
every area above its minimum number of decisions (R43). Any league or area can be switched back
alone.

## Who can do what

| Role | Rights |
|---|---|
| **System-Admin** | Creates leagues, appoints league admins; few people, every change logged |
| **Liga-Admin** | Runs one league: gamedays, results, creating and renaming teams, referees, settings, people |
| **Teammanager** | Own team: roster, transfers (own side), co-managers, scorekeepers; the pass check when the team officiates; sees the own team's referees by name |
| **Scorekeeper** | Scores and runs the pass check at the games their team officiates |
| **Schiedsrichter** | Signs in through Moodle as today; rights on every game of a gameday they signed up for |
| **Officials coordinator** | Referee names, licence checks and the Moodle report across leagues; the `offd` and association accounts |
| **Spieler** | Derived from a linked player record; no logins yet |
| **Public** | Everything published stays public, no login |

**One rule for handing out rights:** you can only give rights you hold yourself, in your own league
or team, never to yourself. Single rights can be given for exceptions.

**Missing a right? Ask for it.** A refused page offers "Request access" for exactly that right.
Everyone who could give it may approve: team managers, then league admins, then platform admins.
The first answer decides; no self-approval; a request stays open 14 days.

## Decided with Chris (45)

| D | Decision |
|---|---|
| D33 | Build everything switched off, then all leagues on at once (after the stage rehearsal, D55); no pilot |
| D34 | A refused user can request the right; anyone who could grant it approves; open 14 days |
| D11 | Referee and player follow from Moodle or a linked record; only admins, managers and scorekeepers are appointed |
| D16 | Referees keep signing in through Moodle |
| D17 | Rights come as bundles, plus single rights for exceptions |
| D18 | The officiating team's scorekeepers score at the field |
| D19 | Every check is bound to the exact team or game |
| D12 | Only internal data is fenced off per league |
| D14 | League admins get a league settings area; the Django admin is for platform admins only |
| D15 | API gameday creation: staff and existing authors only |
| D10 | Current season = newest season with teams; override forward only |
| D13 | The officials department gets its own coordinator role |
| D7 | Day-one roles from a list each league reviews; the old switch decides until R7 |
| D8 | Duplicate league entries cleaned up first |
| D20 | Personal logins by one-time invitation link |
| D21 | Team accounts off per league, between seasons, reversible |
| D22 | League settings area: rules, season, points, eligibility, teams |
| D28 | Interim lock on the open roster write |
| D29 | Hide unpublished gamedays on every API route now |
| D30 | Referees: signing up for a gameday gives rights on all its games |
| D31 | Leagues cannot pull in another league's team or change shared rules |
| D32 | A team belongs to the league of its newest season |
| D25 | No player logins in this project (confirmed by the league admins) |
| D26 | Transfers: each side approves its own (confirmed by the league admins) |
| D27 | Youth leagues are separate leagues (confirmed by the league admins) |
| D35 | Keeps today: the officiating team runs the pass check |
| D36 | Keeps today: whoever created a gameday keeps editing it |
| D37 | Keeps today: team managers see their own team's referees by name |
| D38 | Association accounts become officials coordinators |
| D39 | Templates: shared globally by platform admins, per association by its league admins |
| D40 | League admins create and rename teams |
| D41 | A team in someone's profile still opens their team page until R7 |
| D42 | Shared team accounts cannot hand out roles |
| D43 | Referee signups close on the gameday's date and need a real button click, not a link (#2853) |
| D44 | Missing rights can be requested from "my access" and on the gameday screens, without being refused first |
| D45 | Team join link / QR code: a newcomer creates an account and asks to join the team; no right until approved |
| D46 | Every team playing on the gameday can score its games (teams swap at the field); a finished game only by the league admin |
| D47 | Referees need an officials record and a licence valid on the gameday (coaches also use Moodle) |
| D48 | A scoring check may cost two cached queries; lists filter in the database |
| D49 | The new request handling is switched on by a setting (`AUTHZ_CONTEXT`), off until just before the rehearsal |
| D50 | A league export includes the player records its players reference, marked as personal data |
| D51 | RBAC leads the roster feature: roster checks use the same permission path, actions and rules (including D26) |
| D52 | One rule for which team plays in which league and season, shared by RBAC and the roster app |
| D53 | The roster app owns the roster and transfer pages; its switch-over happens before the rehearsal or after go-live |
| D55 | Everything goes live before the season's first gameday; a stage rehearsal replaces the test weekend, and the first gameday runs hot with the team on standby |

## Technical, confirmed 2026-12-08 to 2026-12-10 (8)

| D | Decision |
|---|---|
| D2 | A team belongs to the league it plays in that season |
| D3 | Everything public today stays public |
| D4 | Cross-league tables and features stay, as public data |
| D5 | Platform admins few; their changes in a league are logged; no "god mode" switch |
| D9 | Stay on MariaDB |
| D23 | Defer nested URLs, error format, per-league throttles |
| D24 | Refusals logged sparingly; kept 90 days, role changes 12 months |
| D54 | A page that only changes your own settings (league switch, account link) declares itself as self-service for the view check |

### W5 readings, 2026-12-12 (3)

| D | Decision |
|---|---|
| D56 | `gameday_designer/views_templates.py` belongs to R5-3 before R6-4 (one open PR per file) |
| D57 | `/league-admin/` — route, URL line and menu entry — ships entirely in R4-3; R6-3 drops the entry |
| D58 | A league-owned ruleset is tenant data and is exported with the league; a shared (NULL-league) ruleset stays unexported |

### W6 reading, 2026-12-15 (1)

| D | Decision |
|---|---|
| D59 | Anyone building a gameday does so with the designer: apply needs the template's write right AND `gameday.edit` (staff only while off, C-87); the config's `template.share` is a coarse "held in some league" hint, not the per-template authority (C-89) |

## Holes found on today's master, closed first (R0)

Unpublished gamedays are readable by anyone through the gameday API. Any logged-in account can
rewrite any team's pass-check roster or create gamedays (creation stays open for staff and existing
authors). A referee can sign up for a gameday that is already over, and a link alone (no click
on a button) signs them up or off. Game writes stay open until the go-live. Reading a team's roster on match day also stays
as today until then (Q27, a known gap).

## Pre-checks before every step ([plan §2.2](./2026-12-01-multi-tenant-rbac-implementation-plan.md#22-pre-checks))

- **Before R0:** master re-measured.
- **Before roles are loaded:** every playing team has a league entry; staff, authors, approvers,
  association and team accounts are placed on each league's reviewed list; template owners are
  known; the authorship snapshot is taken before R3-4.
- **Rehearsal (D55):** switch rows complete, zero differences with everything *off*, rollback works
  without the web admin.
- **Go-live:** the rehearsal is clean in every area, every officiating team has a team
  manager, the notice went out a week ahead.
- **Team accounts off:** every team has an accepted personal manager and scorer.

Chris runs the equivalence check on his machine.

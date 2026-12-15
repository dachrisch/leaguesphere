# Multi-tenant RBAC: implementation plan (v2)

| | |
|---|---|
| **Status** | Proposal v2; every decision confirmed with Chris (last ones 2026-12-12, see the [decision log](./2026-11-27-multi-tenant-rbac-requirements-and-plan.md#decision-log)); the review's [open questions](./2026-12-05-multi-tenant-rbac-plan-review.md#5-open-questions) are empty |
| **Date** | 2026-12-01 (v1), rewritten 2026-12-05 (v2) |
| **Grounded in** | `origin/master` `8d1e28b1a` (release 6.8.0, 2026-12-05), spot-checked on `c52db7b42` and, after the review of 2026-12-07, on `2e67a21d2`. v1 was on `a34514c7a`; it is in this file's git history. **R0 entry re-measures C1–C22 on the then-current master** after rebasing #2601 and this PR, and folds the numbers into §6 before R0-1 |
| **Why v2** | [Plan review (2026-12-05)](./2026-12-05-multi-tenant-rbac-plan-review.md): v1 did not cover self-administration (#2641), missed the open game-write surface and the Moodle-only referee identity, and over-built read isolation |
| **Implements** | [Requirements](./2026-11-27-multi-tenant-rbac-requirements-and-plan.md) R1–R64, plus R65–R73 from the review, the decision session and the regression check |
| **Companion** | [Business design](./2026-12-01-multi-tenant-rbac-business-design.md); the plan on one page: [overview](./2026-12-08-multi-tenant-rbac-overview.md); who builds which PR in parallel: [agent execution plan](./2026-12-08-multi-tenant-rbac-agent-execution-plan.md) |
| **Tracking** | [#2594](https://github.com/dachrisch/leaguesphere/issues/2594), customer issue [#2641](https://github.com/dachrisch/leaguesphere/issues/2641) |

**Build dark, then switch on in one step (D33).** Phases R0–R6 build everything, but every
permission check is routed through a switch (stored per league and area) that starts at *off*, so the old
rules keep deciding and nothing changes for users. Only the R0 security fixes act at once. Then all
leagues and areas go through a pre-season rehearsal on the stage (*shadow*, then *on*, D55) and go *on* together in production, in one step, before the season's first gameday, which runs hot;
there is no pilot league ([§2.1](#21-rollout-one-switch)). R7 removes the old rules. Inside the
build, the order still follows what the leagues asked for: league-scoped write authority (R3),
self-administration (R4), then the data that is not public (R5). Read isolation is narrowed to the rows that are not public: drafts, rosters and pass
checks, officials' personal data, private templates. It uses `visible_to(actor)` querysets instead
of default managers that raise without a tenant.

The numbers: **55 PRs in eight phases (R0–R7)** plus the go-live switch, all S or M. Every
behaviour change sits behind the rollout switch (R1-8), which is *off* for every league and area by default. Every migration is additive until R7.

**Start now, without a decision:** R0-2 (the live `check_teammanager` bug), R0-4 (the
tenancy coverage check), R1-1 (`core/authz` context and port) and R1-2 (the `access` app with
`Grant`; D11 and D17 decided: preset or single-action grants). [§4](#4-the-first-five-prs) specifies them so that a session can pick them up.

---

## 1. Decisions

D1, D6 and the library half of D9 are settled by the thesis and not repeated. **New** marks a
decision the review added. **Decided** marks a decision Chris has taken; the date and rationale
are in the requirements' [decision log](./2026-11-27-multi-tenant-rbac-requirements-and-plan.md#decision-log).

| D | Pick | Why | Needed before | Blocks |
|---|---|---|---|---|
| **D15** new: open write endpoints · **Decided 2026-12-06**, amended 2026-12-07 by Chris | `POST /api/gamedays/` is `GamedayViewSet.create` (router `gamedays/api/urls.py:51`). Its `get_permissions()` returns `IsAuthenticatedOrOwnerOrStaff` for writes, but `create` has no object, so `has_object_permission` never runs and it reduces to *is authenticated*; the reads are `AllowAny` over all gamedays **including drafts**. Until the `gamedays` area is *on*, it is allowed for **staff and for users who have authored a gameday before** (`Gameday.author`); everyone else gets 403. Once the area is *on*, `gameday.create` decides. No prod data check needed: existing authors keep working. The unrouted API class `GamedayCreateView` is deleted. Game writes stay open until R3-4; an interim username-based gate would bring back the identity R7 forbids. | `GamedayViewSet` reads are `AllowAny` over all gamedays including drafts, and `create` needs only a login; Chris: do not lock out people who create gamedays today | R0-3 | R0-3 |
| **D33** new: rollout · **Decided 2026-12-07** (by Chris, details confirmed) | Build everything dark: `LeagueRollout(league or platform, area, mode ∈ off/shadow/on)`, changed only by `SYSTEM_ADMIN`, audited, effective on the next request. Every choke point calls `decide(actor, action, obj, legacy)`, where `legacy` is a **thunk** (`Callable[[], bool]`) evaluated only in *off* and *shadow*: *off* → the legacy check decides; *shadow* → legacy decides, `can()` is compared and logged; *on* → `can()` decides. **No pilot, one switch:** all leagues and areas go to *shadow* for one silent test weekend, then to *on* together; team accounts retire per league between seasons (D21). The per-league, per-area rows stay as the rollback: a problem is set back to *shadow* for that league and area alone. An object follows its own league's switch (the test weekend became the stage rehearsal, D55) | Chris: there is no test league, so all at once; the switch rows keep a rollback small | R1-8 | R2-5, R3, R4, R5, R6, R7 |
| **D34** new: access requests · **Decided 2026-12-07** (by Chris, details confirmed) | Refused on a visible object → "Request access" for exactly that right and scope. Approvers = everyone who could grant it under R66, one level up if none; first decides; approval is an audited `grant()` with R66 re-checked; no self-approval; one open request per right and scope; 14-day expiry; no requests on 404s or for the `SYSTEM_ADMIN` preset; in-app inbox | Users get a missing right without knowing whom to ask; no extra approval configuration | R4-7 | R4-7, R6-6 |
| **D11** new: derived roles · **Decided 2026-12-06** | Store only `SYSTEM_ADMIN`, `LEAGUE_ADMIN` and `TEAM_MANAGER` (plus `OFFICIALS_COORDINATOR` if D13 is taken). `REFEREE` = the actor has an acting official (Moodle session) or an `Official.user` link. `PLAYER` = `Person.user` is set. | Referees are not Django users (`officials/identity.py`); a stored row would duplicate the identity link and drift from it | R1-2 | R1-2, R1-3 |
| **D12** new: read isolation · **Decided 2026-12-06** | `visible_to(actor)` queryset methods on the non-public model sets. No default managers that raise without a tenant, no `execute_wrapper` SQL inspection, no route manifest. Detection is the generative isolation suite plus the view-declaration check. | Public pages read gamedays across leagues anonymously, so `unscoped()` would be everywhere (R20 breaks). The SQL heuristic needed a spike just to see whether it is usable | R1-3 | R5 |
| **D14** new: admin · **Decided 2026-12-06** | `is_staff` ⇔ `SYSTEM_ADMIN`. League admins get `/league-admin/`, a separate `AdminSite` with explicit, tenant-filtered registrations. Co-admins follow the D17 delegation rule: a league admin may appoint co-admins of their own league, audited; the last holder of `people.manage` in a league cannot be removed. | Otherwise 50 admin registrations become an escalation surface | R1-2, R4-1 | R4-1, R4-3, R7-2 |
| **D16** new: actor · **Decided 2026-12-06** | The kernel takes `Actor(user, official_id)`. The official comes from the Moodle session (`acting_official_id`) or from `Official.user` once R2-2 links it. Referees keep the Moodle sign-in; no Django accounts are provisioned for them | A Moodle-only referee has no `request.user`; changing the referee login is out of scope | R1-1 | R1-1, R1-3, R3-6 |
| **D17** new: grant model · **Decided 2026-12-06** | A grant row holds a **preset** (code-defined bundle: `SYSTEM_ADMIN`, `LEAGUE_ADMIN`, `TEAM_MANAGER`, `SCOREKEEPER`) or **one single action**, with a scope (`sys`, `league:<id>`, `team:<id>`). Delegation rule instead of a grant table: grant only what you hold, in a scope you hold it in, with `people.manage` there; never to yourself; last `people.manage` holder of a league protected | Simple for users (presets), one rule for the architecture, exceptions without new roles | R1-2 | R1-2, R1-3, R4-1 |
| **D18** new: scorekeeping · **Decided 2026-12-06** | `game.score` for the officiating team's TMs and `SCOREKEEPER`s, officials signed up for the game's gameday (D30) and the game's LA (R65). Setting the officials is the separate action `game.assign_officials`. `SCOREKEEPER` = team-scoped preset with only `game.score`, granted by the team manager | Field scoring by volunteers without roster rights once team accounts retire | R1-3 | R1-3, R3-4 |
| **D19** new: object-bound kernel · **Decided 2026-12-06** | `can()` matches each grant's scope against the object (review F3); grants loaded once per request | A TM of X must not pass for Y in the same league | R1-3 | R1-3 |
| D7 role seed · **Decided 2026-12-06** | A reviewed CSV per league (out of git), built from `Gameday.author` per league, team accounts (`username == Team.name`), `UserPermissions` "Teammanager" rows and `offd`. **`is_staff` stays authoritative and untouched until R7-2**; no signal derives it from roles before then. | A mechanical `is_staff → SYSTEM_ADMIN` grants too much; deriving `is_staff` early turns role edits into authority changes during the shadow stage | R2-4 | R2-4, R3 |
| D8 SLT uniqueness · **Decided 2026-12-06** | Run `report_duplicate_season_league_teams` on a prod clone. Merge duplicates (union into the lowest pk), then add `UniqueConstraint(season, league)` | Team-manager scope and team visibility read this table | R2-1 | R2-1, R1-4 consumers |
| **D10** new: current season · **Decided 2026-12-06**, forward-only override confirmed 2026-12-07 | `current_season(league)` = the newest `Season` (by `slug`) that has a `SeasonLeagueTeam` row for that league. A league admin can override it in `LeagueSeasonConfig` (R4-3), forward only; SLT rows of current and past seasons can only be deleted by `SYSTEM_ADMIN` (D31). | `Season` has no dates; R5, R36 and team creation all need "the active season" | R1-4 | R1-4 |
| D2 team scope · **Decided 2026-12-08** (technical, as suggested) | Derived from `SeasonLeagueTeam`; no `home_league`; R6 stays an unused option | `Team` has no league FK and moves between seasons | R1-4 | R3-5, R5-2 |
| **D13** new: officials department · **Decided 2026-12-06** (as a preset under D17) | Add a platform preset, `OFFICIALS_COORDINATOR` (scope `sys`), recorded in D17's ADR. It holds only `officials.manage`: the license check, the Moodle report, unmasked official names across leagues and officials import. `offd` gets this role. Rejected: `LEAGUE_ADMIN` in all 13 leagues, which would let it edit gamedays, and `SYSTEM_ADMIN`, which would add league creation and `dbaccess`. | The officials department works across leagues; none of the five roles fits without granting far too much | R3-6 | R3-6, R3-7 |
| D3 public reads · **Decided 2026-12-08** (technical, as suggested) | Everything public today stays public and anonymous: snapshot, sitemaps, share widget, liveticker, game-progress page and feed, public gameday list and detail, league tables, officials list. Under D12 no manifest is needed: public routes read published rows | Embeds and SEO | R5-1 | R5 |
| D5 god mode · **Decided 2026-12-08** (technical, as suggested) | `SYSTEM_ADMIN` may enter any league as its admin; every write it makes there carries an `AuditEvent`. Its cross-league view is the main Django admin (`SYSTEM_ADMIN`-only, D14); no extra route. No header. Few `SYSTEM_ADMIN`s; 2FA is a separate project. | A self-set header is an audit marker, not a control | R3-2 | R3, R4-5 |
| D4 cross-league · **Decided 2026-12-08** (technical, as suggested) | Published aggregations (league points, national tables) are ordinary public queries. `EligibilityRule.eligible_in`, `TeamRelationship` and transfers are authorization inputs (R3-5), never read scopes | No tenant loop, constant queries (R54) | R3-5 | R3-5 |
| D9 DB platform · **Decided 2026-12-08** (technical, as suggested) | Stay on MariaDB | — | — | — |
| **D20–D22, D25–D27** · **Decided 2026-12-07** (D25–D27 confirmed by the league admins 2026-12-08, Q19) | Invitations as one-time links (D20); team accounts deactivated per league, between seasons, after every team has a personal TM (D21); the `/league-admin/` registrations (D22); no player logins in this plan (D25); transfers approved per side (D26); youth leagues are separate leagues (D27) | See the requirements' [decision log](./2026-11-27-multi-tenant-rbac-requirements-and-plan.md#decision-log) | — | R4-1…R4-5, R3-5 |
| D23–D24 · **Decided 2026-12-08** (technical, as suggested) | Deferrals and R22 limited to export (D23); denial sampling and retention (D24) | See the requirements' [technical decisions](./2026-11-27-multi-tenant-rbac-requirements-and-plan.md#technical-decisions) | — | R4-5, R7-3 |
| **D28–D32** · **Decided 2026-12-07** (D30 changed by Chris) | Interim roster-PUT gate (D28); hide drafts on every gameday read route now (D29); **referee rights come from the gameday signup**: an official signed up for a gameday may score and run the pass check on all its games; setting a game's officials is `game.assign_officials`, which gives no rights (D30); cross-league guards on SLT, rulesets and eligibility (D31); a team's current league is its newest-season SLT league (D32) | See the requirements' [decision log](./2026-11-27-multi-tenant-rbac-requirements-and-plan.md#decision-log) | R0-3 | R0-3, R0-5, R1-3, R3-3, R3-4, R3-6, R4-3 |
| **D43** new: signup window · **Decided 2026-12-08** (#2853) | Referee signups close on the gameday's date (`gameday.date < localdate()` is refused); add and cancel are POST with CSRF, GET is 405; the D30 rights honour only a signup created on or before the gameday's date; no association rule (referees work across leagues) | Under D30 a signup is a grant, and today it accepts past gamedays and mutates on GET | R0-7 | R0-7, R1-3 |
| **D44** new: request without a 403 · **Decided 2026-12-08** | "My access" has a free request form (a visible team or league, a preset, a reason); on the gameday screens a missing action shows "Request access" instead of disappearing; D34's approvers and rules | Hidden actions never produce the 403 that offers a request, and not every grant can be validated before the first gamedays | R4-7 | R4-7, R6-6, R6-7 |
| **D45** new: team join link · **Decided 2026-12-08** | TM or LA creates a reusable team join link + QR (48 h default, 7 days and 30 uses at most, revocable); using it creates an account and files an access request, `SCOREKEEPER` by default; no right until approved; registration stays staff-only otherwise | People without an account cannot request at all | R4-8 | R4-8 |
| **D46** new: playing teams score, finished games locked · **Decided 2026-12-08** (late feedback) | `game.score` also for the TMs and scorekeepers of every team playing on that gameday; a `beendet` game only for its LA and `SYSTEM_ADMIN` | Teams swap games at the field; finished results must not change by accident | R1-3 | R1-3, R3-4 |
| **D47** new: referee licence · **Decided 2026-12-08** (late feedback) | The acting official must be an `Official` row (as today) with a licence valid on the gameday's date; required for the signup and the D30 rights | Coaches use Moodle too | R0-7 | R0-7, R1-3 |
| **D48** new: D46 query budget · **Decided 2026-12-08** (PR review) | The D46 check may use R54's second cached query (the gameday's teams, cached per gameday and request); single-object checks only, list paths use a join in `scopes_for` | D46 needs the gameday's teams | R1-3 | R1-3, R3-7 |
| **D49** new: `AUTHZ_CONTEXT` setting · **Decided 2026-12-09** (R1-7 review) | The request-actor middleware runs only with `AUTHZ_CONTEXT` on (default off); on before M2; `CanPermission` rebuilds the actor itself; conflicts go to the `authz.audit` logger until the audit table | The middleware costs a query on views that never ask `can()` | R1-7 | R1-5, R1-7, M2 |
| **D50** new: player records in the export · **Decided 2026-12-09** (R7-3 review) | `export_league` copies only the `Person` rows the league's players reference, flagged personal, as copies; never a delete or a full-table copy | R51 needs usable names | R7-3 | R7-3 |
| **D51** new: RBAC leads the roster feature · **Decided 2026-12-10** (roster plan #2908) | Roster choke points use `decide()` with the request's actor and catalogue actions only; missing actions come from RBAC first; views declare, tables get tenancy rows and export paths; D26 binds the transfer override; on a file conflict RBAC merges first | One authorization path for the shadow evidence and the rollout | R3-1, R3-5, R5-2, R7-3 | R3-5, R5-2, R7-3 |
| **D52** new: one season rule · **Decided 2026-12-10** | Team ↔ league ↔ season only from `gamedays/service/season.py`; the roster app may wrap it | Grants and visibility decide through it | R1-4, R2-1 | R5-2 |
| **D53** new: roster ownership and timing · **Decided 2026-12-10** | The roster app owns the roster and transfer views; R3-5 keeps the pass-check API, the roster write path, the pass-check app (D35) and `teammanager/`; R5-2, R7-3 and R2-4 follow the roster tables; the roster switch-over is done before M2 or starts after M3 | No double rewiring; valid M2 evidence | R3-5 | R2-4, R3-5, R5-2, R7-3, M2 |
| **D54** new: `self_service` views · **Decided 2026-12-10** (technical) | The view check accepts `self_service = True` with a docstring naming whose context changes and where ownership is checked | Own-context writes are no grantable right | R2-2, R3-1, R6-2 (it arrived with #2924, after R3-1, for R6-2 and R2-2) | R2-2, R6-2 |
| **D55** new: hot first gameday · **Decided 2026-12-10** (Chris) | M2's silent test weekend becomes a pre-season shadow rehearsal on the stage (scripted flows per league and role up to the R43 floors) plus a dress rehearsal with everything *on*; go-live before the first gameday, which runs hot with standby and per-league rollback | No gamedays before the season | M2, M3 | M2, M3 |
| **D56–D58** · **Decided 2026-12-12** (coordinator, within the plan) | D56 `gameday_designer/views_templates.py` is R5-3's before R6-4's; D57 `/league-admin/` (route, URL line and menu entry) ships entirely in R4-3 and R6-3 drops it; D58 a league-owned ruleset is tenant data and is exported with the league, while a shared NULL-league ruleset stays unexported (matrix and export map move in R4-3) | See the [decision log](./2026-11-27-multi-tenant-rbac-requirements-and-plan.md#decision-log) and §1.2 | R4-3, R5-3, R6-4, R7-3 |

---

### 1.1 Readings and additions recorded while building W4 (2026-12-11)

These settle what the rows left open; the coordinator decided them within the plan and reported each to Chris on #2868.

- **D31, removing a team from a league entry:** the LA may take a team out of their league's entry for the current season while that team has no game in that league and season (a team that withdrew after the copy). Removing a team that has played, deleting an entry or removing its last team stays `platform.configure`. A team that was never in any entry may be added by the target league's LA. Copying a whole season decides per target league, so an *on* league ignores `is_staff`.
- **R3-6, referees:** composing a crew goes through `game.score` on the scorecard's officials PUT (R3-4) and through `game.assign_officials` on the staff and department pages; claiming, taking over or clearing a `GameOfficial` row in self-service keeps the typed-name proof or `officials.manage` in every mode. An LA removes a signup through a POST-only route (`OfficialSignupRemoveView`).
- **R3-7, masking:** a team that plays or referees on a gameday sees that gameday's referees (D37 on a `Gameday`); pending transfers show names to the approver of either side (D26). **Check before go-live:** the officials service modules still take an `is_staff=` argument, fed by `reveals_official_names`; R6-5 confirms that every officials API path masks by role.
- **R3-8, templates:** a PRIVATE template belongs to its league, so that league's LA may edit it; a league is "in association X" when its current season (D10, `current_season`) has a team of X; a template without a league is owner and SYSTEM_ADMIN only.
- **R2-4 and D42:** seeded team accounts get the preset `TEAM_ACCOUNT` (= `TEAM_MANAGER` without `people.manage`); every seeded grant records its source in `RoleAudit.source`, so the rehearsal report can tell intended widenings from unintended ones.
- **Catalogue additions:** `team.create_mock` (PLATFORM, `misc`), `matchreport.read` and `league.overview` (LEAGUE, LA preset, `misc`), `analytics.read` and `dbaccess.request` (PLATFORM, SYSTEM_ADMIN, `misc`).
- **Kernel entry points:** `core.authz.mode_for()` and `shadow_compare()` (list pages pick the mode per league and record their comparisons; `decide()` is built on both), `audit_write()` for D5, `core.authz.drf.OfficialAuthentication` (filled in by `access`, so lower apps never import it), the `can_required` decorator for function views, and `self_service = True` for views on the user's own context (D54).
- **Open for later rows:** the Django admin and management commands write no `AuditEvent` yet (R4-6 or R7-2); a `CanPermission` guard against object checks with `per_object=False`; the scorecard's summary and roster pages still refuse a Moodle-only referee (R6-5); the rehearsal's scripted flows per league and role (D55) need an owner before W6.

### 1.2 Readings and additions recorded while building W5 (2026-12-12)

Same rule as §1.1: these settle what the rows left open; the coordinator decided them within the plan and reported each to Chris on #2868.

- **D56 and D57** are in the requirements' decision log: `views_templates.py` goes to R5-3 before R6-4, and `/league-admin/` (route, URL line and menu entry) ships entirely in R4-3.
- **W5 file handovers beyond the two decisions:** `league_manager/urls.py` goes from L3 (R1-7, merged) to L13 (R4-3) for the `/league-admin/` mount; `access/service/rollout.py` (with its tests) goes to L13 for R4-6's "fewer than two SYSTEM_ADMIN grants" refusal, which must sit in `apply_rollout` — the single write path shared by the admin action and the `set_rollout` command — not only in the admin form; `gamedays/models.py` is lent to L7 for `GamedayQuerySet.visible_to` (queryset/manager only, no schema change, no migration); `gamedays/api/game_views.py` is lent to L7 as well, because L8 has no W5 work in it; `journey/api/progress_views.py` stays L7's (R5-1) while `journey/views.py` is L9's (R5-3).
- **`/league-admin/` has two gates on purpose.** The site and its menu entry are part of the `people` area (a league "is on" for the site when `people` is *on* there); each model edit decides through the catalogue action's own area (`ACTION_AREA`: `league.configure` and `team.manage` → `gamedays`, `people.manage` → `people`, `league.create` → `admin`) with `legacy=False`. A league with `people` *on* and `gamedays` *off* therefore opens the site and refuses every configuration edit — the area table's "its SLT edits still follow `gamedays`".
- **R5-2 targets today's `passcheck` tables.** The roster app is not the system of record yet, so R5-2 adds the `visible_to` querysets to `passcheck.models`, wires `teammanager`, and closes R0-5's known GET gap when `visibility` is *on*; the roster R2 relocation follows it (D51, D53). The `visibility`-area probe uses the catalogue's canonical mapping — `mode_for(actor, "gameday.read_draft", obj, league)` — pinned by a test that `ACTION_AREA["gameday.read_draft"] == "visibility"`; the admitted reader then passes the object-bound `roster.read`/`passcheck.read` kernel check, so a signed-up referee keeps the derived D30 right that a bare `visible_to` set would drop.
- **D10's override reaches `current_season` through a provider, not an import.** `gamedays` may not import `league_table` (layer contract) and `apps.get_model("league_table", …)` is caught as a dynamic back-edge by `check_app_boundaries.py`, so `gamedays/service/season.py` accepts a `Q`-returning provider that `league_table/apps.py` registers; the season query stays one round trip. Also in R4-3: `gamedays/service/season.py`, the `site_header.html` Clear-cache hunk, the `scripts/view_actions_allowlist.txt` line it removes, and the now-unused constant.
- **`season.py` has one owner per wave, and R5-2 consumes its helpers.** R5-2's reviewer caught `teams_for(league, current_season(league))` as the D32-rejected alternative (a team that moved from L1 to L2 leaked into L1's league admin's view), so **R4-3 adds `teams_currently_in(league)`** — the D32 rule in one query, `current_league_ids` as the predicate — and **R5-2 imports it** instead of expressing the season rule a second time (D52). Consequence: R5-2 opens in round 1 but merges at the start of round 2, after R4-3; L10 does not edit `season.py`.
- **D58 is in the requirements' decision log:** league-owned rulesets are exported with the league; the matrix and the export map move together in R4-3, and a NULL-league shared ruleset stays unexported.
- **R4-6's two-`SYSTEM_ADMIN` precondition touches merged test fixtures.** The guard lives in `apply_rollout`, so the 26 existing tests that switch the platform `admin` area on with a single `SYSTEM_ADMIN` create a second one (the row's requirement); the refusal is a `RolloutError` naming the rule. This is fixture work, not a behaviour change.
- **Stage baseline:** `agent-ref` stays pinned to the wave base (`455cc4f07`); a ref rebuild and the open lanes' rebase happen **together**, never ref alone — only a release (`check_version_sequence`) or a lane conflict forces them. Independent work that merges to master in the meantime does not change the ref/cand pair.
- **R6-3's `/league-admin/` expectation is withdrawn:** matchreport's RBAC wiring is R3-9 (merged); L11's W5 work is designer-only.
- **W5 closed 2026-12-13 (`7109fdcb1`):** R6-4 #3049 was the last PR; its stage run was clean (ref `c11b88a4` -> cand `14272bc63`, 69 probes, 0 diffs, noise floor 0, `migrate --check` rc 0). `ConfigView` no longer sends `is_staff`; the designer reads `permissions` through `useDesignerPermissions`. Two follow-ups are registered in #2868 rather than settled here: **C-87** (`ScheduleTemplateViewSet.apply` is still `IsStaffOrReadOnly` - it must go through `gameday.edit` before M2) and **C-89** (`ConfigView` decides the sharing actions on a fresh, league-less template, so with the areas on a league admin gets `false`). Until C-87, the designer's Apply button is a coarse visibility proxy on `template.share`.

## 2. Phases and gates

**Merge points.** Only six points change behaviour. Each is a fixed set that is merged or switched
together and announced:
- **M1:** the R0 live fixes R0-2, R0-3, R0-5 and R0-7;
- **M2:** the pre-season rehearsal on the stage (D55), once all of R0–R6 is merged;
- **M3:** the go-live switch;
- **M4:** retiring team accounts, per league;
- **M5:** R7-1 and R7-2 together, the point of no return;
- **M6:** R7-5, which drops the old tables.

Every other PR merges with its wave (W0–W7, one merge per wave) and must show zero diffs. The list, with the preconditions
and how to undo each point, is in the
[agent execution plan §4.1](./2026-12-08-multi-tenant-rbac-agent-execution-plan.md#41-merge-points).

```mermaid
flowchart LR
  R0["R0 · 6 PRs<br/>live fixes, coverage check,<br/>k6 baseline"] --> R1
  R1["R1 · 8 PRs<br/>core/authz, access, kernel,<br/>/api/me, context, rollout switch"] --> R2
  D["D7 D8 D10 D11 D14"] -.-> R2
  R2["R2 · 6 PRs<br/>SLT unique, identity links,<br/>role seed tool, shadow"] --> R3
  R3["R3 · 9 PRs<br/>writes routed through<br/>decide(), all off"] --> R4
  R3 --> R5
  R4["R4 · 7 PRs<br/>self-administration,<br/>access requests"] --> R6
  R5["R5 · 5 PRs<br/>non-public visibility"] --> R6
  R6["R6 · 6 PRs<br/>frontend, switcher,<br/>offline, request button"] --> ROLL
  ROLL{{"go-live, one switch:<br/>stage rehearsal shadow + on (D55),<br/>then all on before the first gameday"}} --> R7
  R7["R7 · 5 PRs<br/>remove old rules,<br/>audit, export, load test"]
```

Every PR carries the repo gates from `AGENTS.md`, which the tables do not repeat:

- TDD, with a red test first,
- `assertNumQueries` in every touched test (the diff-scoped gate),
- 100 % branch coverage of every changed function per shard, Python and frontend,
- `black` and `eslint`,
- `lint-imports`, `check_app_boundaries.py`, `check_scope_coverage.py` and `check_frontend_boundaries.py`,
- the source size budget, radon grade E and the props budget,
- `check_openapi_schema.py` plus `check_generated_types.py` (new endpoints regenerate the schema and the `ls-client` types),
- DCO.

**Equivalence.** With every league *off*, every PR **after R0** must produce zero diffs on the agent stage; R0-2, R0-3, R0-5 and R0-7 change behaviour on purpose and list their declared diffs per PR. "Zero diffs" is measured, not assumed: R0-6 records the real response bodies of the public surface (gameday list, detail, `/games/`, `/api/gameday/list/`, league table, liveticker, snapshot) on the pre-R0 commit, re-records them once R0's last PR lands (after the declared diffs are accepted), and a golden test diffs them after every R1–R6 PR with all leagues *off*. The
go-live switch ships `scripts/equivalence/intended-rbac-go-live.json`, following the `intended-phase2-cutover.json`
pattern. Migrations are **additive until R7** (expand/contract), so `ref` keeps running on the
shared DB. This matters because the roadmap's caveat says the shared-DB stage cannot judge a
schema change. The agent stage still exists (confirmed by Chris, 2026-12-07): `servyy-test.lxd`, the
`ls_agent_stage` ref/cand pair. It is reachable only from the laptop, so an agent session on the
codey/opencode server requests a stage run from a laptop agent instead of attempting it itself.

| Phase | Entry | Exit |
|---|---|---|
| **R0** decisions & live fixes | #2601 merged (or this review accepted); pre-checks A1, A2 ([§2.2](#22-pre-checks)) | Chris has confirmed or overruled every suggested decision (done: the last ones on 2026-12-10); requirements corrected (done in the decision session, §9); R0-2/R0-3 merged; coverage check green over every model (62 on `c52db7b42`); k6 baseline stored (R0-6) |
| **R1** foundation (inert) | none (D11, D12, D14, D16–D19 decided) | Kernel matrix suite green for every preset × action in §3.4 + R65–R67; `lint-imports` green with `access` placed; zero equivalence diffs; `/api/me/*` contract tests |
| **R2** data & shadow | R1 exit; D7, D8, D10 | Pre-checks B1–B8 green ([§2.2](#22-pre-checks)). On a prod clone: SLT duplicates 0; identity audit 0 ambiguous, unmatched list accepted; the seed command works per league (`--league`); the shadow comparator logs for any league in *shadow* |
| **R3** route writes | R2 exit; D5, D13 for their PRs | Every write choke point goes through `decide()`; zero equivalence diffs with every league *off*; matrix tests green with a test league *on*: cross-league write → 403 (visible) / 404 (invisible), DB unchanged; offline 403 handled |
| **R4** self-administration | R3-2, R3-3 | With a test league *on*: its league admin **without `is_staff`** can appoint/remove TMs and co-admins of that league only; invitations accepted end-to-end on stage; `/league-admin/` shows only leagues that are *on*, and only the admin's own; `/admin/` needs a `SYSTEM_ADMIN` grant once the platform area `admin` is *on* |
| **R5** non-public visibility | R3 for the app | Generative suite green for a league *on* and unchanged legacy behaviour for a league *off*; public routes byte-identical (snapshot ETag parity) |
| **R6** frontend & offline | R1-6; R5 for menus that depend on visibility | No `is_staff`/`useIsStaff` read in frontend code; switcher E2E; per-role menu tests |
| **R7** contract & audit | R4, R5, R6 exit; **every league *on* in areas 1–7 and the platform areas for one full season weekend** (`team-accounts` may stay *off* in a league) | `is_staff` only as `SYSTEM_ADMIN`'s admin gate (inventory test); legacy checks and `decide()`'s legacy branch removed (R7-1); security audit signed; k6 3-league run within budget vs the baseline stored by R0-6. **The phase closes after R7-5, in the release after R7-1**: the legacy tables are dropped one release after their last reader goes, so "legacy tables removed" is an R7-5 exit, not an R7-1 one |

### 2.1 Rollout: one switch

Nothing below is a PR: it is the operation that switches the new rules on once R0–R6 are merged.
Chris decided (2026-12-07) that there is **no pilot**: there is no test league, so every league and
every area switches together. The switch is still stored per league and area (`LeagueRollout`,
R1-8), because that keeps a rollback small: a problem in one league or one area is set back to
*shadow* alone while the rest stays *on*. A `SYSTEM_ADMIN` sets it in the admin (one bulk action
for all rows); every change is audited and takes effect on the next request.

**Areas** (one `LeagueRollout` row per league and area; the shadow report and a rollback use them):

| # | Area | What changes when it is *on* | Built in |
|---|---|---|---|
| 1 | `gamedays` | Creating, editing, publishing gamedays and results; seasons and league membership | R3-2, R3-3 |
| 2 | `people` | Role management, invitations, access requests, `/league-admin/` (its SLT edits still follow `gamedays`, the same rule as R3-3), the audit view, the team join link, "Request access" on the gameday screens | R4-1…R4-5, R4-7, R4-8, R6-6, R6-7 |
| 3 | `scoring` | `game.score` and `game.assign_officials` at the field | R3-4 |
| 4 | `rosters` | Rosters, transfers, pass checks, team manager views | R3-5 |
| 5 | `officials` | Self-service, import, name masking | R3-6, R3-7 |
| 6 | `templates` | Gameday designer templates of the league | R3-8 |
| 7 | `visibility` | Drafts, rosters, pass checks, officials' data and private templates by grant | R5-1…R5-3 |
| 8 | `team-accounts` | Shared team accounts deactivated (per league, between seasons only) | R4-4 |

Platform-wide areas (`league` = NULL): `admin` (the Django admin needs a `SYSTEM_ADMIN` grant, R4-6),
`officials-dept` (`OFFICIALS_COORDINATOR` replaces the `offd` username check, R3-6), `misc`
(matchreport, journey, help, home, dbaccess, chat agent, R3-9). They switch with everything else.

**Steps:**

1. **Prepare** (pre-checks B and C, [§2.2](#22-pre-checks)). For every league, run `seed_roles --league <slug>` from its reviewed CSV (D7), which
   also names the `SYSTEM_ADMIN`s. Existing accounts get their grants this way; invitations for new
   people start at the go-live, when `people` is *on* (no early slice, Q26). Check that at least two `SYSTEM_ADMIN` grants are active.
2. **Pre-season rehearsal on the stage (D55).** On the production clone, every league and every area except `team-accounts` to *shadow*, and scripted gameday flows run per league and role (LA, TM, SCOREKEEPER, a signed-up referee, an anonymous visitor) until every area reaches its floor; then a dress rehearsal with every area *on*, the same flows plus the self-service tools. During the shadow part the old rules decide, the new ones are compared and logged. Gate: **0 widening
   disagreements** across all leagues, every narrowing one on its reviewed list, **and a minimum
   number of decisions per area** (R43). Zero decisions produce zero disagreements, so an area below
   its floor (a flow the scripts don't cover yet) is reported as *not exercised*,
   never as green. **What shadow compares per area:** checks compare `can()` with the legacy thunk;
   `visibility` compares, for a sample of requests, the ids the legacy queryset returns with the ids
   `visible_to(actor)` returns; `people` has no legacy path (its actions are new), so it is not part
   of the widening gate and is proven by the R4 test gate instead. Writes by Moodle-only referees
   are refused today and allowed by D30: they are declared, intended widenings on the reviewed list,
   not a failed gate. An area below its floor is not green: extend the scripts until it reaches the floor. If the
   gate fails, fix and repeat the rehearsal.
3. **Go live in one step** (pre-checks D1–D4). Every league, areas 1–7 and the platform areas to *on* together, on a
   weekday without gamedays and after a notice to all league admins a week ahead. Equivalence:
   `intended-rbac-go-live.json`. Rollback: the affected league and area back to *shadow*; everything
   back to *shadow* if the problem is general.
4. **Team accounts** (pre-checks E1–E3). Area 8 per league, only between seasons, and only when every team of that
   league has a personal TM who has accepted (D21).

**No early slice (Q26, decided 2026-12-08).** The PR review suggested turning `people` on early for one
volunteer league, so its admin could appoint people and send invitations before the go-live. Chris
declined: every area, `people` included, goes *on* in the one switch of step 3 (D33), so there is one
go-live date and nothing to explain twice. The switch would allow it technically; it is not used.

**Season timing (D55):** the go-live happens on a weekday before the season's first gameday, because `scoring` changes with it; that first gameday runs hot, with the team on standby and the per-league rollback ready.

**Rollback after team accounts are retired.** Once a league's `team-accounts` is *on*, its
`scoring`, `rosters` and `misc` cannot be set back alone (R1-8 refuses): first
`retire_team_accounts --league <slug> --reactivate`, then the area. If nobody can open the web
admin, `set_rollout` on the server does the same.

**After a partial rollback.** Mixed states exist only while one league or area is set back. An
object follows its own league's switch: a referee's rights on a game follow the game's league; a
team's rights follow its current league (D32). A transfer between a league that is *on* and one that
is *off* needs the new rule on the *on* side and the old rule on the other. Public pages do not
depend on the switch.


### 2.2 Pre-checks

Every check that has to pass before a step of the rollout, in one place. A step does not start
while one of its checks is red. Data checks run **read-only on a prod clone** (Django shell, no
writes); their results go into the per-league review, never into git, because they name people.

| # | Before | Check | How | Passes when | If it fails |
|---|---|---|---|---|---|
| **A1** | R0 starts | Facts are current | Rebase #2601 and this PR on master; re-run C1–C22 (§6) with the commands stated there | §6 updated; no PR row cites a moved line | Fix the rows before R0-1 |
| **A2** | R0-2…R0-5, R0-7 | Baselines on the pre-R0 commit | R0-6: k6 run and golden public responses; record the commit hash | Both stored; golden test green | R0-2…R0-5 wait |
| **B1** | R2 exit | No duplicate league entries (D8) | `manage.py report_duplicate_season_league_teams` | 0 after the merge migration | Merge first; the kernel takes the union meanwhile |
| **B2** | R2 exit | Every active team has a league (D32, R66) | Query `q1` | Every listed team gets an SLT row or a written verdict; **the verdicts are written by each league's admin in the B7 review** (Chris, 2026-12-10) | No TM grant possible for that team; it cannot score or run the pass check after go-live |
| **B3** | R2 exit | Identities resolve (R2-3) | `audit_identity_links --league <slug>` (R2-3) for every league | 0 ambiguous; unmatched list accepted | Resolve by hand |
| **B4** | R2 exit | Staff are known | Query `q2`: every `is_staff` and `is_superuser` user, with their activity per league | Every one has a verdict per league in the CSV (role or nothing); at least **two** `SYSTEM_ADMIN`s named; user 1 not proposed | Seed waits |
| **B5** | R2 exit | Nobody who does league work today is left out (regression check §3) | Query `q3`: authors of gamedays, game logs and events, transfer approvers (mapped to a league through SLT of the named season) and pass-check submitters per league. **Run it after B2's verdicts** — a transfer whose destination team has no SLT row in the named season is silently dropped from the mapping, and B2 exists because such teams exist — and **before R3-4 merges**: R3-4 makes `TeamLog.author` `SET_NULL`, so later deletions erase who scored. `PlayerlistTransfer.current_team` is a `Playerlist`, not a `Team`, so only the destination league is recoverable; a transfer *out* of a league is invisible here | Each person is on the league's CSV or has a verdict; the result is stored with the league reviews | Seed waits |
| **B6** | R2 exit | Special accounts are placed | Query `q4`: association accounts (D38), `offd` and its `is_staff` flag, team accounts (username = a `Team.name`, D42), profile-linked users without a "Teammanager" row (D41), profiles with no user (`q4_orphans`) and the per-team split (`q4_split`) | Association accounts (named list, not a count) and `offd` → `OFFICIALS_COORDINATOR`; team accounts seeded without `people.manage` (D42); profile users listed; orphan profiles reported per team (nothing to seed); `q4_no_tm` (teams with no `Teammanager` at all) is the gap E1's 'every team has a personal TM' closes | Seed waits |
| **B7** | R2 exit | Each league confirms its list (D7) | The league's admin reviews the CSV | Signed off by every league | That league's rows are not seeded |
| **B8** | R2 exit | Template owners are known (D39) | Query `q6`: `ScheduleTemplate.created_by`, `updated_by`, `sharing`, `association` | Every GLOBAL template has a `SYSTEM_ADMIN` owner; every ASSOCIATION template has an owner who is an LA of a league in that association | Re-own those templates by hand before R3-8 |
| **C1** | Rehearsal (D55) | Rollout rows complete | `check_rollout_rows` | 0 gaps (13 × 8 + 3 rows) | Re-run the seed migration |
| **C2** | Rehearsal (D55) | Nothing changed with every area *off* | Golden test (R0-6) and Chris's equivalence run on the agent stage | 0 diffs beyond R0's declared ones | Fix the PR that diffs |
| **C3** | Rehearsal (D55) | Rollback works without the web admin | `set_rollout` on stage: one league and area to *shadow* and back | Mode changes and is audited | Fix R1-8 first |
| **C4** | Rehearsal (D55) | Roles are loaded | `seed_roles --league <slug>` for every league; at least two active `SYSTEM_ADMIN` grants | Every league seeded | That league stays *off* |
| **D1** | Go-live | The pre-season rehearsal is clean (R43, D55) | `report_authz_disagreements` over the rehearsal | 0 widening outside the intended list (R2-5); every area above its floor | Fix and repeat the rehearsal |
| **D2** | Go-live | Match day works on the first weekend | Query `q5`: teams that officiate a game in the first weekend after go-live | Every one holds a TM grant (team account or person) | Seed it, or go-live waits |
| **D3** | Go-live | People know | Notice to every league admin | Sent a week ahead; go-live on a weekday before the season's first gameday (D55) | Move the date |
| **D4** | Go-live | The dbaccess audit trail starts populated (D20) | Query `q7`: `AccessRequest.approver` | Every approver holds a `SYSTEM_ADMIN` grant | Add them to the CSV before go-live |
| **E1** | A league's team accounts retire (R4-4) | Personal accounts are ready | `retire_team_accounts --league <slug> --dry-run` | Every team of the league has an accepted personal TM; every team that officiates has an accepted person with `game.score` | Wait; the command refuses anyway |
| **E2** | The first R4-4 | Invitations can reach people | A production mail backend, or Chris accepts the risk in writing | Either one recorded | No team account retires |
| **E3** | A league's R4-4 | The new rules carry the load | That league's `scoring`, `rosters` and platform `misc` are *on* | All three *on* | R4-4 refuses |

**Queries** (read-only, `python manage.py shell` on the prod clone; `latest` is the newest season with a finished game, see below):

```python
from django.contrib.auth.models import User
from django.db.models import Count, Q
from gamedays.models import (Association, Gameday, Gameinfo, Gameresult, Season,
                             SeasonLeagueTeam, Team, TeamLog, UserPermissions, UserProfile)
from gameevents.models import GameEvent
from passcheck.models import PasscheckVerification, PlayerlistTransfer

# "latest" = the newest season with a finished game (`gameFinished` set; `Gameresult` rows
# exist from scheduling on, with NULL scores, so they do not mean "played"). Ordering by slug
# alone would pick a season that was only just created (2027 on 2026-12-10: 2 gamedays, no
# finished game), which makes q1 and q3 empty.
latest = (Season.objects.filter(gameday__gameinfo__gameFinished__isnull=False)
          .distinct().order_by("-slug").first())

# q1: teams scheduled to play (a Gameresult row) or to officiate in the latest season, without an SLT row in it
played = set(Gameresult.objects.filter(gameinfo__gameday__season=latest).values_list("team", flat=True))
officiated = set(Gameinfo.objects.filter(gameday__season=latest).values_list("officials", flat=True))
in_slt = set(SeasonLeagueTeam.objects.filter(season=latest).values_list("teams", flat=True))
q1 = (played | officiated) - in_slt - {None}

# q2: staff and superusers
q2 = User.objects.filter(Q(is_staff=True) | Q(is_superuser=True)).values("id", "username", "is_staff", "is_superuser", "last_login")

# q3: who did league work, per league (latest season)
q3 = {
    "gameday_author": Gameday.objects.filter(season=latest).values("league__name", "author__username").distinct(),
    "teamlog_author": TeamLog.objects.filter(gameinfo__gameday__season=latest).values("gameinfo__gameday__league__name", "author__username").distinct(),
    "event_author": GameEvent.objects.filter(game__gameday__season=latest).values("game__gameday__league__name", "author__username").distinct(),
    # a transfer has no league: map its new team to a league through SLT of the named season.
    # Inner join: a destination team with no SLT row in that season is silently dropped (run
    # q3 after B2's verdicts). current_team is a Playerlist, not a Team, so only the
    # destination league is recoverable - a transfer out of a league is invisible here.
    "transfer_approver": PlayerlistTransfer.objects.exclude(approved_by=None).filter(
        new_team__seasonleagueteam__season=latest,
    ).values("new_team__seasonleagueteam__league__name", "approved_by__username").distinct(),
    "passcheck_user": PasscheckVerification.objects.filter(gameday__season=latest).values("gameday__league__name", "user__username").distinct(),
}

# q4: special accounts
q4_assoc = User.objects.filter(username__in=Association.objects.values("abbr")).values("username")
q4_offd = User.objects.filter(username="offd").values("username", "is_staff", "is_superuser")
# association accounts: the code's only test is username == Association.abbr (officials/views.py:716-719).
# Not association accounts: a team account whose team has an association stays a team account (q4_team, D42);
# Moodle association officials are Official rows without a Django user and act as an actor with an
# `official_id` and no `user` (D16).
q4_team = User.objects.filter(username__in=Team.objects.values("name")).values("username", "is_staff")
# D41 reads an *account*: a user with a "Teammanager" row on any of their profiles holds the role and
# needs no fallback, so exclude by Django user (two hops: UserPermissions.user -> UserProfile.user).
# A profile with user NULL cannot be linked at all and is reported separately (q4_orphans).
q4_linked = UserProfile.objects.exclude(team=None).exclude(user=None).exclude(
    user__in=UserPermissions.objects.filter(permission__name="Teammanager").values("user__user")
)
q4_profile = q4_linked.values("user__username", "team__name")  # D41 fallback list
# profiles that can never be linked (user NULL), reported per team
q4_orphans = UserProfile.objects.exclude(team=None).filter(user=None).values("team__name").annotate(n=Count("pk"))
# per-team count of unlinked profiles, for the CSV review (NOT E1's input)
q4_split = q4_linked.values("team__name").annotate(n=Count("pk")).order_by("team__name")
# teams with no "Teammanager" row at all: the gap E1's "every team has a personal TM" closes.
# Built from Team so a team with no profile is still listed; limited to teams that play now
# (SLT of the latest season, plus q1's teams B2 is placing), so retired teams do not count as gaps.
q4_no_tm = Team.objects.filter(
    Q(seasonleagueteam__season=latest) | Q(pk__in=q1)
).distinct().exclude(
    pk__in=UserPermissions.objects.filter(permission__name="Teammanager").values("user__team")
).values("name")

# q5: teams officiating in the first weekend after go-live (set the dates)
q5 = Gameinfo.objects.filter(gameday__date__range=("YYYY-MM-DD", "YYYY-MM-DD")).values("officials__name").distinct()

# q6: template owners and sharing (D39)
from gameday_designer.models import ScheduleTemplate

q6 = ScheduleTemplate.objects.values("pk", "sharing", "association__abbr", "created_by__username", "updated_by__username")

# q7: dbaccess approvers (D20)
from dbaccess.models import AccessRequest

q7 = AccessRequest.objects.exclude(approver=None).values("approver__username").distinct()
```

**Not collectable:** who creates teams today (D40) — `Team` has no `created_by`
(`gamedays/models.py:67-77`). That is a decision input, not a query: D40 seeds every league admin
with `team.manage`, so the first team created after go-live has no author either.

Results of A1, B1–B8 and D1–D4 are recorded in the review doc's [go-live log](./2026-12-05-multi-tenant-rbac-plan-review.md#11-go-live-log) (counts only, no names);
the named lists stay with the league reviews.

---

## 3. PR sequence

Size **S** < 300 changed lines, **M** 300–700. Paths are on `8d1e28b1a`.

### R0 · Decisions, live fixes, invariants (7 PRs)

| PR | Title | R-ids | Files | Tests | Migration · rollback | Size |
|---|---|---|---|---|---|---|
| R0-1 | `docs(rbac): AGENTS.md and the ADR stub for the grant model` | — | `AGENTS.md` (`GameProgressPageView` is public, X11), ADR stub for D11/D17/D18/D13 (presets, single actions, `SCOREKEEPER`, `OFFICIALS_COORDINATOR`; R32). The requirements and business design were already corrected in the decision session | docs | none · revert | S |
| R0-2 | `fix(teammanager): call check_teammanager()` | R9 | `teammanager/views.py:59` (it only sets `allow_button_view` for the template; the writes at 92–176 already call `check_teammanager()`) | red test first: a user with `user.team == team` but no "Teammanager" row gets `allow_button_view = False`; a team manager gets `True` | none · revert | S |
| R0-3 | `fix(gamedays): gameday API: create for staff and existing authors, no drafts for others` | R45, R49 | `gamedays/api/gameday_views.py` `GamedayViewSet` (router `gamedays/api/urls.py:51`; reads `AllowAny` over `Gameday.objects.all()` including drafts, `create` effectively login-only because `IsAuthenticatedOrOwnerOrStaff` has no object to check): `create` is allowed for staff and for users who have authored a gameday before (`Gameday.author`, D15); every gameday read route hides `DRAFT` gamedays and their games from everyone but staff and the author (D29): the viewset's list/detail, `GamedayRetrieveUpdate` (`GET /api/gameday/<pk>/`), `GamedayScheduleView` (`/api/gameday(s)/<pk>/details`), `/api/gamedays/<pk>/games/`, `/api/gameday/list/`, and the routes that serve a draft's games by game id (an unlocked gameday goes back to DRAFT and keeps its games): `GET /api/gameinfo/<pk>/`, `/api/gamelog/<id>`, `/api/game/<pk>/setup`, `GET /api/game/<pk>/officials`, `/api/gameday/<pk>/officials/<team>` (`GamesToWhistleAPIView`), `game/<pk>/summary\|roster`, and the HTML `GamedayListView`/`GamedayDetailView` (`gamedays/views.py:72,181`), all through one helper `hide_drafts(qs, user)`. The unrouted API class `GamedayCreateView` (:347) is deleted. **ETag:** `generate_gameday_list_etag` (used at :164 and :302) and `generate_gameday_games_etag` (:104, for `/games/`) hash their inputs but no actor, so once drafts depend on the actor one URL has two bodies under one ETag; the actor's visible scope (`""` for anonymous) goes into the ETag input and actor-dependent responses get `Cache-Control: private` and `Vary: Authorization, Cookie` **Also (regression check 2026-12-08):** `/api/snapshot/?status=DRAFT` (`snapshot.py:216-219` honours an explicit `DRAFT` filter for anonymous callers), `GamedayGameDetailView`, `/api/game/<id>/feed` and the liveticker hide drafts too. | through the URL, not the class: author ETag ≠ anonymous ETag and a 304 only within one audience; `Gameday.author` defaults to pk 1 (`SET_DEFAULT`), so user 1 must not become a draft reader by accident: the default moves to a system user without a usable login, or user 1 is excluded from the author rule; anonymous 401/403, a logged-in user who never authored a gameday 403, an existing author 201, staff 201 on create; anonymous and other users never see a draft or its games on any of these routes, the author and staff do; query count `?status=DRAFT` on the snapshot returns no draft to non-authors; | data migration: a system user and the new `author` default (`gamedays/models.py:113`, `Gameday.author` only — `TeamLog.author` at `:348` is R3-4's and becomes nullable with `SET_NULL`, so deleted users' scoring rows are not collapsed into one system identity) · reverse migration. Declared equivalence diffs: drafts and their games disappear for non-authors on every listed route; create refused for users without a gameday | M |
| R0-4 | `ci(rbac): tenancy coverage matrix over all models` | R4, R12, R23 | `scripts/check_tenancy_coverage.py` (walks `**/models.py` and `**/models/*.py`, nested apps such as `league_manager/chat_agent/` and the `access/models/` package included), `scripts/tenancy_matrix.txt` (model → tenant path → public/non-public), `scripts/tests/test_check_tenancy_coverage.py`, `.circleci/scope-mapping.txt` | fixture trees: unlisted model fails, stale row fails, nested `models.py` and a `models/` package found; raw-SQL sites outside migrations limited to `db_guard.py:79`, `reset_demo_database.py:59` | none · drop the step | S |
| R0-5 | `fix(passcheck): interim gate on the roster PUT` | R10, R45 | `passcheck/api/views.py:112` `PasscheckRosterAPIView.put` (today `IsAuthenticated`: any account rewrites any team's gameday roster and creates a verification, `passcheck_service.py:381-393`) The team check tests the **caller's** team (playing or officiating on the gameday), not the roster's team (`PermissionHelper(pk)` would lock out the officiating account). Also closes the transfer self-approve hole: a team account can POST `action_type=approved` for its own transfer today (`passcheck/views.py:170-222`). | the team must play or officiate on that gameday; the caller is staff, the gameday's author or passes the team check this file's read path already uses (`passcheck/api/views.py:32,73`); everyone else 403, DB unchanged. The gate is replaced by `can()` in R3-5 (D28). **Known gap:** `PasscheckRosterAPIView.get` sets `is_user = True` for any login (`passcheck/api/views.py:87`) and returns unmasked rosters on the gameday's date; R0-5 does not change the GET (Q27, decided 2026-12-08: the read stays open until R3-5/R5-2, a known gap, so nobody at the field loses roster access early), R3-5/R5-2 close it the officiating team's account still PUTs the opponent's roster; a team account cannot approve its own transfer; | none · revert | S |
| R0-6 | `test: pre-R0 baselines: k6 and recorded public responses` | R29, R56 | **Lands first in R0**, on the pre-R0 commit (hash recorded). `load-test-k6.js` run on stage; results stored under `docs/`. `scripts/equivalence/public_golden/` with the recorded bodies of the public surface (gameday list, detail, `/games/`, `/api/gameday/list/`, league table, liveticker, snapshot) and a golden test that replays them | baseline stored and referenced by R7-4 by commit hash; golden test green on the pre-R0 commit. **R0 re-records once its last PR lands**: review the pre→post-R0 delta against R0-2, R0-3 and R0-5's declared diffs (only R0-3 touches the recorded public surface), accept them *at that point*, then re-record and commit the new bodies as R0's baseline — so R1–R6 diff against the post-R0 recording and later drift on that endpoint is visible instead of being carved out forever | none | S |
| R0-7 | `fix(officials): signup window and POST-only signup` | R37, R45 | `officials/service/signup_service.py` `create_signup` (lines 39-102: today only quota and duplicate checks, no date check) refuses `gameday.date < localdate()` with a new `SignupClosedError`; it also refuses an official without a licence valid on the gameday's date (D47, same rule as the game officials' licence check); `officials/views.py:839-873` `OfficialSignUpView` / `OfficialSignUpCancelView` move from `get` to `post` (GET → 405); `officials/urls.py:237-250` unchanged paths; `officials/templates/officials/signup/sign_up_list.html` buttons become forms with `{% csrf_token %}`; the view shows the refusal as a message (D43). Report, do not delete, existing signups whose `created_at` date is after their gameday's date (a count for the go-live log); the R1-3 predicate ignores them. Check `seed_demo_data` for past-dated signups | red tests first: past gameday refused and no row written; today's and a future gameday allowed; GET on add and cancel → 405; POST without CSRF → 403; POST with CSRF adds and removes; quota and duplicate behaviour unchanged; query-count assertions on every changed test. **Declared diffs:** signup add/cancel by GET now 405; a signup for a past gameday is refused; a signup by an official without a valid licence is refused (D47) | none · revert | S |

### R1 · Foundation, inert (8 PRs)

| PR | Title | R-ids | Files | Tests | Migration · rollback | Size |
|---|---|---|---|---|---|---|
| R1-1 | `feat(core): authz port and request context` | R17, R18, R35 | `core/authz/__init__.py`, `core/authz/context.py` (contextvar: actor + active league), `core/authz/actor.py` (`Actor(user, official_id)`, no model imports), `core/authz/port.py` (`can()`, `scopes_for(actor, action)` returning the league and team ids the actor holds an action in, for `visible_to` querysets in lower layers; `register_policy()`, `PolicyNotRegistered`), `core/authz/errors.py` (one shared 403 detail for refused actions, used by R3-4 and R4-7), `core/tests/test_authz_*.py` | set/reset, nesting restores the previous value, exception path, `sync_to_async` copy, unregistered policy raises; one test that the shared 403 detail never matches the scorecard's session-expiry pattern (`scorecard_v2` `conflict.ts:156-170`) | none · revert | S |
| R1-2 | `feat(access): Grant, RoleAudit, the action catalogue and the access app` | R1, R2, R3, R32, R40, R47, R67 | `access/{apps,models,managers,admin}.py`, `access/actions.py` (catalogue: keys, labels, scope types, presets; R67), `access/migrations/0001_initial.py`, `settings/base.py` `INSTALLED_APPS`, `.importlinter` (`access` in the second layer next to `home`). **Layout fixed now** so no later PR splits a file against the 900-line budget: `access/models/` (one module per model: grant, audit, rollout, invitation, request), `access/service/`, `access/api/`, `access/views/`, `access/admin/` (incl. `/league-admin/`) | DB rejects duplicate rows and every invalid (preset/action, league, team) combination; an action whose scope type does not match is refused; `bulk_create`/`update` derive the keys; `RoleAudit` per change; `GrantAdmin` read-only; `queryset.delete()` on grants refused outside `revoke()` | additive · `migrate access zero` | M |
| R1-3 | `feat(access): kernel can() over grants, actions and predicates` | R8, R33–R37, R65, R66 | `access/policy.py` (`can`, `scopes_for`, the R66 delegation rule), `access/predicates.py`, `access/apps.py` `ready()` registers with `core.authz`. Needs R1-2 and R1-4 | parametrised presets × actions from §3.4 plus R65–R67; single-action grant equals the same action from a preset; TM of team X denied on team Y in the same league; officiating-team TM and SCOREKEEPER allowed `game.score` on that game only; predicates take a **game** and look up its gameday (`is_signed_up_official(actor, game)`); a referee signed up for the game's gameday is allowed `game.score` and pass-check read and submit on every game of that gameday, and nothing on other gamedays; a `GameOfficial` row or a name claim gives no rights (D30); `game.assign_officials` for the LA and the officiating TM only; rights over a team only in its current league (D32); every R66 escalation path denied; grants loaded in 1 query, cached per request. `REFEREE` is derived from `actor.official_id` here; the `Official.user`/`Person.user` paths arrive with R2-2 `passcheck.run` for the officiating team's TM and SCOREKEEPER on games that team officiates (D35); the author may `gameday.edit` gamedays they created and nothing else (D36); `game.score` and `passcheck.run` match `officiating_team(game) == grant.team` in **any** league, not only the team's current league (a team may officiate in a youth league, D27); TM sees its own team's officials unmasked (D37); `team.manage` for the LA (D40); a seeded team account holds TM without `people.manage` (D42); | none · revert | M |
| R1-4 | `feat(gamedays): current season and derived team membership` | R5, R36 | `gamedays/service/season.py` (`current_season(league)` and `teams_for(league, season)` as module functions; `gamedays/models.py` stays untouched until L4) | team that changed leagues: no rights in the old league for the new season; duplicate SLT rows tolerated (union) until R2-1 | none · revert | S |
| R1-5 | `feat(access): DRF, view and template adapters` | R34, R35, R31 | `core/authz/drf.py` (`CanPermission(action)`), `core/authz/views.py` (`CanRequiredMixin`), `access/templatetags/access.py` (`{% can %}`), `access/context_processors.py` | adapters call `can()` once per object; anonymous published read short-circuits | none · revert | S |
| R1-6 | `feat(access): /api/me/leagues and /api/me/permissions` | R27, R54 | `access/api/{views,serializers,urls}.py`, `league_manager/urls.py`, `schema/` regen, `packages/ls-client` generated types | contract tests; ≤ 2 queries independent of grant count; ETag | none · revert | S |
| R1-7 | `feat(access): request actor and active league` | R13, R14, R17 | `access/middleware.py` (builds `Actor` from `request.user` and the session's acting official; it does **not** call `restore_moodle_session`, which rotates the remember-me cookie and stays in the self-service entry views that already write the new cookie back; resolves the league from the URL kwarg `league_slug`, the token header or the session `active_league`; sets the `core.authz` context and resets it in `finally`), `settings/base.py` `MIDDLEWARE`. **DRF authenticates Knox tokens inside the view, not in middleware** (`DEFAULT_AUTHENTICATION_CLASSES`: Knox, then session), so the middleware's actor is only provisional: `core/authz/drf.py` rebuilds the actor (and resolves the token-header league) in `APIView.initial()` after authentication, before any permission runs. `access/authentication.py` `OfficialSessionAuthentication` admits a **Moodle-only referee** (D16) as an actor with `official_id` and no user, and enforces CSRF like `SessionAuthentication` | each source; a Knox-token request (as the designer, passcheck, scorecard and journey SPAs send) gets the token's user as actor, not `AnonymousUser`; a Moodle-session request without a Django user gets an official actor and is refused without a CSRF token; conflicting sources → 403 plus audit; context reset after an exception; anonymous → empty actor; parallel scorecard requests never rotate the cookie; no source → no league (views resolve it from the object, R26) | none · flag `AUTHZ_CONTEXT`, removed in R7-2 | M |
| R1-8 | `feat(access): per-league rollout switch and decide()` | R41, R44, R45, R68 | `access/models/rollout.py` `LeagueRollout(league FK null, area, mode ∈ off/shadow/on)` with a derived non-null `scope_key` (`sys` / `league:<id>`) and `UniqueConstraint(scope_key, area)`, the same pattern as `Grant` (MariaDB allows duplicate NULLs in a unique index); a data migration seeds every row (13 leagues × 8 areas + 3 platform rows); a new league is seeded *off* for its eight league areas when it is created (there is no platform state to copy: platform rows exist only for `admin`, `officials-dept` and `misc`); **a missing row means *off***; `check_rollout_rows` reports gaps; **`set_rollout --league <slug\|all> --area <area\|all> --mode <mode>`** is a management command that works without the web admin (break-glass rollback, audited), because once the `admin` area is *on* the web admin itself needs a grant. Neither the admin nor the command lets `scoring`, `rosters` or `misc` drop below *on* for a league whose `team-accounts` is *on*: the legacy checks there use `username == team.name` (`team_permission.py:22,31`, `home_service.py:143`) and would lock out the personal TMs, so `retire_team_accounts --reactivate` comes first `core/authz/port.py` `decide(actor, action, obj, legacy)` with `legacy` a thunk evaluated only in *off*/*shadow* and `rollout_mode(league, area)` (one cached query per request), admin for `SYSTEM_ADMIN` with `RoleAudit`-style audit rows and a bulk action that sets every league and area at once (the go-live, §2.1) | default *off* for every league and area; a duplicate platform row is rejected by the DB; a missing row behaves as *off*; `set_rollout` changes rows and audits them; a rollback of `scoring`/`rosters`/`misc` is refused while `team-accounts` is *on*; in *on* the legacy thunk is called **zero times**; *off* returns the legacy result; *shadow* returns legacy and logs a disagreement; *on* returns `can()`; mixed-league objects follow their own league; ≤ 1 query per request | additive · `migrate` back; all *off* = today's behaviour | S |

### R2 · Data, identity and shadow (6 PRs)

| PR | Title | R-ids | Files | Tests | Migration · rollback | Size |
|---|---|---|---|---|---|---|
| R2-1 | `fix(gamedays): unique SeasonLeagueTeam(season, league)` | R4, D8 | `gamedays/models.py:85-91`, migration (merge duplicates, then constraint) | merge keeps the union of teams; constraint violation; report command returns 0 | additive in effect (rows merged) · reverse drops the constraint, merges are not split (documented) | S |
| R2-2 | `feat(gamedays,officials,access): Person.user, Official.user and linking on Moodle sign-in` | R7, D16 | `gamedays/models.py` `Person`, `officials/models.py` `Official`, migrations; the Moodle sign-in view offers a logged-in Django user to link their account to the official they just signed in as (confirmed by the user; no username or name matching; **refused for shared team accounts** (`username == Team.name`) and for accounts holding a seeded team-account grant, so a field device cannot hand REFEREE rights to everyone using it); `officials/identity.py` falls back to `Official.user` only behind flag `AUTHZ_OFFICIAL_LINK` (removed in R7-2); `access/policy.grants_for` derives `REFEREE` from `Official.user` and `PLAYER` from `Person.user` | `SET_NULL`; one-to-one; a link needs both a Django login and a Moodle sign-in; fallback off by default; derived roles | additive · reverse migration | M |
| R2-3 | `feat(access): audit_identity_links --league` | R7, R22 | `access/management/commands/audit_identity_links.py`, `access/service/identity_matching.py` | `Person` ↔ `UserProfile`: matched/ambiguous/unmatched on seeded data; never uses username; several `UserProfile`s → ambiguous; 20-vs-50-char names compared prefix-tolerantly. Officials are only reported as linked/unlinked: `external_id` cannot be matched to a Django user, so official links come from R2-2's sign-in flow | none · revert | M |
| R2-4 | `feat(access): seed_roles from the reviewed mapping` | R41, R42, R36 | `access/management/commands/seed_roles.py` (`--csv`, `--dry-run`); the CSV also names the `SYSTEM_ADMIN`s (the only way the first ones exist, since R66 forbids self-grants) **Proposal sources (regression check §3):** besides `Gameday.author`, team accounts, "Teammanager" rows and `offd`: `TeamLog.author` and `GameEvent.author` per league, `PlayerlistTransfer.approved_by`, `PasscheckVerification.user`, association accounts (`username ==` an association abbreviation, → `OFFICIALS_COORDINATOR`, D38), `UserProfile.team` users without a "Teammanager" row (D41), and every `is_staff` user with an explicit verdict per league; user 1 is dropped (`Gameday.author` defaults to pk 1). Team accounts are seeded as `TEAM_MANAGER` **without** `people.manage` (D42). The demo seeds (`seed_demo_data.py`, `seed_scorecard_demo.py`) write grants and rollout rows too. | named people → `SYSTEM_ADMIN`; team accounts → `TEAM_MANAGER(team)`; `UserPermissions` Teammanager → `TEAM_MANAGER`; `offd` per D13; unknown user fails; idempotent every proposal source produces a row; team accounts get no `people.manage`; user 1 never proposed; | data only · delete `Grant` rows | M |
| R2-5 | `feat(access): shadow comparator at the choke points` | R41, R43 | `access/shadow.py`; one call each in `gamedays/permissions.py` (2 classes), `gamedays/season_rollover_views.py:33` `StaffOnlyMixin`, `gamedays/views.py` test_funcs (335, 394, 639, 721, 734), `gamedays/api/gameday_views.py:73`, a new shared helper on the game write path (events, gamelog, setup, score, possession, halftime, finalize, officials; next to `device_lock_response`), `passcheck/api/views.py` roster PUT, `officials/selfservice/policy.py`, `gameday_designer/permissions.py`, `gamedays/service/team_permission.py`, `league_manager/chat_agent/data_access.py`; `report_authz_disagreements` command | outcome unchanged; disagreement logged as widening/narrowing; decisions counted per league and area for the R43 floor; game writes compared against `game.score`; ≤ 1 cached query grants D7 seeds on purpose (UP-TMs, authors, D30 referee writes, D35 pass checks, D36 own gamedays) that legacy denies are listed as **intended widenings** and do not fail the R43 gate; | none · set the areas back to *off* (no separate `AUTHZ_SHADOW` flag: shadowing is a rollout mode, and env flags exist only for code that must run before any rollout row can, each naming its removal PR) | M |
| R2-6 | `feat(access): apply Person links from the reviewed audit` | R7 | `audit_identity_links --apply` (`Person.user` only) | idempotent; refuses while ambiguous > 0 | data only · set FKs back to NULL | S |

### R3 · Write authorization per app (9 PRs, routed through `decide()`, *off* until a league switches)

| PR | Title | R-ids | Files | Tests | Migration · rollback | Size |
|---|---|---|---|---|---|---|
| R3-1 | `ci(rbac): views declare their action` | R31 | `scripts/check_view_actions.py` (AST: every DRF view and `View` with unsafe methods names a `CanPermission`/`CanRequiredMixin` action, `public_read = True` with a docstring, or `self_service = True` with a docstring naming whose context changes and where ownership is checked (D54)), allowlist that may only shrink | undeclared view fails; allowlist entry removed when its app flips | none · drop the step | S |
| R3-2 | `feat(gamedays): gameday and result writes through can()` | R8, R34, R35, R45 | `gamedays/permissions.py`, `gamedays/views.py` (test_funcs above, `StaffDeleteView`), `gamedays/api/gameday_views.py:73` + create/publish/auto-assign, `result_views.py:35,100,137` `gameday_views.py:270-280` `migration_plan` and the designer migrate button (`views.py:204`, `gameday_detail.html:133`). **Own gameday (D36):** the author keeps `gameday.edit` on gamedays they created (update, publish, designer state, auto-assign, result edits, gamelog undo, `gamedays/permissions.py:21,54`). | matrix per action; LA of A on B's gameday → 404/403, DB unchanged; `SYSTEM_ADMIN` write writes an `AuditEvent` (D5) author edits their own gameday, not another one in the same league; LA without `is_staff` can run `migration_plan`; | additive (`AuditEvent`) · area *off* | M |
| R3-3 | `feat(gamedays): seasons and league membership setup` | R4, R36, R45 | `gamedays/season_rollover_views.py` (6 `StaffOnlyMixin` subclasses, `GamedayCreateChooserView`) Rollover list and update (`:40,76`) per league for the LA; setup lists only the LA's leagues; copy (`:174`, `copy_league_teams` across all leagues) runs per league for the LA, whole-season copy is `SYSTEM_ADMIN`. | season create = `SYSTEM_ADMIN` (global table); SLT setup/copy/assign = LA of that league, **except** adding a team whose current league (D32) is another league, which needs `SYSTEM_ADMIN` or that league's LA, and deleting or emptying SLT rows of the current or a past season, which is `SYSTEM_ADMIN` only (D31); team create adds the SLT row in one transaction; escalation test: LA of A cannot pull B's team into A an LA's copy touches only their league; | none · area *off* | S |
| R3-4 | `feat(gamedays,gameevents): game.score for the officiating team` (with D46: also the teams playing that gameday; `beendet` games only for the LA) | R39, R58, R64, R65 | `gameevents/api/views.py` `GameEventsAPIView`, `gamedays/api/game_views.py` (gamelog post and delete at 249, setup, possession, score `GameScoreAPIView.put` at 615, `can_release_lock` at 371), `game_device_views.py` (halftime, finalize, lock release at 115), `result_views.py:35` (game officials: decided as `game.score` on that game, one decision per write; every preset that holds `game.assign_officials` also holds `game.score`, so the only narrowing is a single `game.assign_officials` grant and a crew edit on a finished game by a non-LA, accepted 2026-12-11; because the scorecard writes the crew as part of "Spiel starten", `useGameStart.ts` PUTs `/api/game/<id>/officials` before the setup PUT and aborts on failure, `result_views.py:36-41`, #1634; a crew row gives no rights under D30, so this widens nothing); the DRF default `IsAuthenticatedOrReadOnly` on these views is replaced by `CanPermission`, which admits R1-7's official actor; `GameEvent` and `TeamLog` get a nullable `official` FK (additive), because `author` is a `User` FK and cannot hold a Moodle-only referee; `scorecard_v2/src/offline/sync/` `scorecard_v2/views.py:47` (`LoginRequiredMixin`) admits the official actor; the v1 game picker (`scorecard/.../SelectGame.jsx:24`, keyed on the username) lists games by grant or signup; `officials/api/views.py:33,51,105,174` (crew picker, crew positions, needed for "Spiel starten") get `CanPermission` with the official actor and masked names (R38); resetting a game to "Geplant" releases its device lock in the status service, not only in the Django admin (`gamedays/admin.py:145-158,188`); the recorder of a gamelog entry may still delete it within `game.score` (`game_views.py:315-342`). | officiating TM/SCOREKEEPER 2xx, other team 403, LA 2xx, anonymous 401; a Moodle-only referee (official actor, CSRF token) 2xx on a signed-up gameday and the write stores `official`; referee only when signed up for the game's gameday (a signup removed by the LA ends it at the next request); every scoring write records its actor on the written row, **which already happens**: `GameEvent.author` (`gameevents/models.py:64`, nullable, `SET_NULL`, documented as the actor) and `TeamLog.author` (`gamedays/models.py:348`) are set by every writer (`game_views.py:299,308,639`, `result_views.py:111`, `gameevents/api/views.py:322`), so R3-4 adds no *author* column and no audit insert; a test asserts the column is set on each write path. **One migration is still needed on `author` itself:** `TeamLog.author` is `SET_DEFAULT` with `default=1`, and no writer relies on the default (`append.py:293` documents that the magic id is always bypassed), but *deleting* a user rewrites their historic scoring rows to user 1. R3-4 makes it `null=True, on_delete=SET_NULL`, matching `GameEvent.author` ("the log outlives its users"); a system user would collapse every deleted scorer into one identity instead, and the new `official` FK does not replace `author` for Django users; the request's query-count assertion covers it and R7-4's k6 run compares the scoring path against R0-6; the full "Spiel starten" flow (crew PUT, then setup PUT) succeeds for the officiating TM, a SCOREKEEPER and a signed-up referee, and the crew PUT is 403 for anyone without `game.score` on that game; device-lock release LA of the game's league only; a forged league in an event payload is ignored (R58); refused ops use R1-1's shared 403 detail, so they stay terminal and are not treated as a re-login a Moodle-only referee opens scorecard_v2 and loads the crew picker; reset to Geplant releases the lock for an LA; | additive (`GameEvent.official`, `TeamLog.official`; `TeamLog.author` nullable, `SET_NULL`) · area *off* | M |
| R3-5 | `feat(passcheck,teammanager): roster, pass check, transfer and team manager views through can()` **(narrowed by D53: the roster and transfer management views move to the roster app, which wires them itself per D51)** | R9, R10, R36, R45 | `passcheck/views.py` (108-116, PermissionHelper sites), `passcheck/forms.py:36,44,130`, `passcheck/api/views.py` (replaces R0-5's gate), `passcheck/service/passcheck_service.py`, `teammanager/views.py` (`edituser`, `deleteuser` now POST-only, outside the switch: a declared equivalence diff) **Pass check (D35):** `passcheck.run` for the officiating team's TM and SCOREKEEPER on the games it officiates (today the officiating team's account lists its games, reads both rosters and submits, `passcheck_service.py:35-58,381`); the passcheck SPA (`passcheck/src/common/games.ts`) lists games by grant or signed-up gameday and accepts the official actor; partner teams' rosters (`TeamRelationship.additional_teams`, `passcheck_service.py:214-271,381-393`) may be read and written within a pass check on a gameday where the related team plays; the date rule (`:178-183`) exempts LA and `SYSTEM_ADMIN`; an LA without a team sees their league's games (`:38`); completion status (`:355-375`) counts per checked team, whoever submitted. **Transfers:** none in R3-5 (D53): the roster app builds the two-sided workflow (per-side approval, the receiving-side view, the approver for teams without an SLT row) and wires its views through `decide()` itself (D51); R3-5 only checks that the actions it uses (`transfer.approve`) behave per D26 in the kernel tests. | TM own team only; each transfer side approved by its team's TM or its league's LA (D26); referee reads/submits pass checks only for games of gamedays they are signed up for (D30); gameday-date rule kept; eligibility bridge does not widen officiating TM and SCOREKEEPER run the pass check on that team's games only; a signed-up referee gets the games list; a verification by a referee counts as completed; | none · area *off* | M |
| R3-6 | `feat(officials): self-service, import and offd through can()` | R37, R45, D13 | `officials/selfservice/policy.py` (`can_edit_official`, `SelfServiceWriteMixin`, `can_take_over_typed_name`, `can_reclaim_official`), `navigation.py`, `officials/import_views.py`, `officials/views.py:588,604` **Import** (`import_views.py:144-318`; the upload has no league and external rows have none) is `officials.manage` (OC, `SYSTEM_ADMIN`), not "LA of the target league"; manual internal/external entry (`officials/views.py:425,475,489,499`) and staff-on-behalf edits, multi-add, claims and unassign (`selfservice/policy.py`, `external.py`, `assignment.py:40-152`, `claim.py`, `dffl.py`) are `officials.manage`, `GameOfficial` rows also `game.assign_officials`; the gate calls `restore_moodle_session` before `decide()`. | the LA of the gameday's league can remove a signup, which ends the referee's rights (D30); self-service per actor (Moodle session and `Official.user`); import = LA of the target league; `offd` via `officials.manage`; no username comparison left OC imports and enters manually; a cookie-only referee is not bounced to login; | none · area *off* | M |
| R3-7 | `feat(core,officials): role-driven name obfuscation` | R38 | `core/serializer_utils.py:16-37`, `officials/api/serializers.py` (139, 167, 288, 307, 414, 64, 108), `passcheck/views.py:249` `officials/views.py:96,108` (statistics), `:158,195,288-289,639` and `gamedays_hooks.py:18-25` (TM sees its **own team's** officials unmasked, D37), the association list `:674-719` with Moodle e-mails (`serializers.py:108`) → `OFFICIALS_COORDINATOR` (D38). | output per actor: public masked, same-gameday official unmasked (X9), LA unmasked in own league TM unmasked on own team's games only; OC unmasked everywhere including statistics; | none · area *off* | M |
| R3-8 | `feat(gameday_designer): template writes through can()` | R8, R45 | `gameday_designer/permissions.py`, `views_templates.py` (incl. `ConfigView` 485-503), `views_swiss.py`, `service/template_actions.py`, `serializers.py` Additive nullable `ScheduleTemplate.league` FK with a backfill from `TemplateApplication` gamedays; a template without a league follows the platform `misc` row. **Sharing (D39):** GLOBAL = `SYSTEM_ADMIN`, ASSOCIATION = LA of a league in that association. Mock-team creation (`views_templates.py:342,382`) is its own `SYSTEM_ADMIN` action. | owner/LA/`SYSTEM_ADMIN` per sharing level; `ConfigView` returns permissions, keeps `is_staff` key until R6-4 sharing level per role; backfill sets the league where a template was applied; | none · area *off* | M |
| R3-9 | `feat: remaining staff gates (matchreport, journey, help, home, dbaccess, chat_agent)` | R45, R52 | `matchreport/views.py:111,186,202,224`, `journey/views.py:177`, `league_manager/help/registry.py:287`, `home/service/home_service.py:130-155` (username fallback removed), `home/service/cards/providers.py:618`, `dbaccess/views.py:64` (`SYSTEM_ADMIN`), `league_manager/chat_agent/data_access.py:133-142` (merged on master: team by username, staff sees drafts) Also `matchreport/views.py:119` (hard 403 for non-staff) and `:130-150`, the list scoped to the actor's leagues (`:65`); `journey/views.py:59,99,139,146`; home "Saisons" link (`home_service.py:116,173`) and the staff context's newest gameday per actor league, drafts excluded; `chat_agent/help_tools.py:75` uses the registry's `visible_to()`; **profile team (D41):** `UserProfile.team` stays a read-only fallback for the home page, chat scope and association templates until R7. | per view and role; `team_for_user` from the `TEAM_MANAGER` grant; split if > 700 lines an LA without `is_staff` opens a match report of their league; a profile-linked user keeps the team home page; | none · area *off* | M |

### R4 · Self-administration for leagues (8 PRs, #2641; area `people`)

| PR | Title | R-ids | Files | Tests | Migration · rollback | Size |
|---|---|---|---|---|---|---|
| R4-1 | `feat(access): league role management` | R40, R66 | `access/views/roles.py`, templates under `access/templates/access/`, `access/urls.py`, menu entry | delegation rule (R66): presets first, single actions as "advanced"; LA grants TM/SCOREKEEPER only for teams in SLT(league, current season) and co-admins only in own league; TM grants co-TM/SCOREKEEPER for own team; never to self, never more than the grantor holds; last `people.manage` holder protected; every change audited and effective on the next request | none · area `people` *off* | M |
| R4-2 | `feat(access): invite personal accounts` | R7, R40, R66 | `access/models.py` `Invitation` (email, preset or action, scope, token hash, expiry 14 days, single use), `access/views/invite.py` (one-time link shown to the inviting admin; mailed too once a mail backend exists, D20), **a pending-invitations list** per league and team with copy and **regenerate** per row | invite → accept → new account created with the invitee's own password, grant active; an **existing** account is linked only after the invitee logs in as it, and the invite never sets or resets a password on an existing account; the acceptor is not the grantor and, if the account has an email, it matches the invited one; R66 is checked again on accept (the grantor may have lost rights); expired/reused token refused; regenerating invalidates the old token; pending invite grants nothing | additive · area *off* | M |
| R4-3 | `feat(access): /league-admin/ site for league configuration` | R35, R52, D14, D22 | `access/league_admin.py` (`LeagueAdminSite`, `TenantModelAdmin`), registrations for `LeagueRuleset`, `LeagueSeasonConfig`, `TeamPointAdjustments`, `EligibilityRule`, `OverrideOfficialGamedaySetting`, `SeasonLeagueTeam`; migrations: nullable `LeagueRuleset.league` (shared rulesets stay `NULL` and read-only; editing one gives the league its own copy), `LeagueSeasonConfig.current_for_league` (nullable, = `league_id` when the row is the override, else `NULL`, with a plain `UniqueConstraint`; this holds on MySQL/MariaDB, where a conditional unique constraint is ignored, W036) for the D10 override, forward only **Also registered (regression check):** `LeagueGroup` (`league_table/admin.py:17`), `TeamRelationship` (`passcheck/admin.py:13`, with the D31 guard), the `LeagueRulesetTieBreak` inline, the pass-number fix (`Player`, which `passcheck/forms.py:89-96` sends to the league office) and **`Team`** for `team.manage` (D40: create, rename, logo for teams in or entering the league's SLT). The officials-list cache (`officials/views.py:198`, 24 h) is invalidated on `GameOfficial` save, replacing the staff "Clear cache" button (`league_manager/views.py:160-169`). | LA of A sees and edits only A's rows; LA cannot open `/admin/`; shared rulesets read-only; the override cannot move back to an older season; an `EligibilityRule` that names another league in `eligible_in` needs that league's LA or `SYSTEM_ADMIN` (D31; semantics verified in the PR); SLT rules as in R3-3; SLT rows of current and past seasons cannot be deleted by an LA LA creates and renames a team; edits league groups and tie-breaks; | additive · area *off* | M |
| R4-4 | `feat(access): retire shared team accounts per league` | R7, R9 | `access/management/commands/retire_team_accounts.py --league` (`is_active = False`, D21; `--dry-run` lists what would block it, pre-check E1), login notice. It is the league's area `team-accounts` and needs `scoring`, `rosters` and `misc` *on* first: until then the username-as-identity code (`passcheck/api/views.py:32,73`, `home_service.py:143,155`, `team_permission.py:22,31`, `chat_agent/data_access.py:135`) and field scoring still need the team account | a retired team account cannot log in; refuses while a team of the league has no accepted personal TM, while a team that officiates games has no accepted person holding `game.score` for it (TM or `SCOREKEEPER`), or while the league's `scoring`, `rosters` or platform `misc` area is not *on*; per league; `--reactivate` reverses it, also for one team (`--team`) as the match-day fallback | data only · reactivate accounts | S |
| R4-5 | `feat(access): audit view for league admins` | R47 | `access/views/audit.py`, `access/management/commands/purge_audit.py` | LA sees own league's grant changes and denials; denial rows sampled once per actor/route per 10 min; retention 12 months / 90 days (D24) | additive · revert | S |
| R4-6 | `feat(access): Django admin needs a SYSTEM_ADMIN grant` | R46, R69 | `league_manager/admin.py` (or the admin site's `has_permission`): access requires an active `SYSTEM_ADMIN` grant, not only `is_staff`; platform area `admin` in `LeagueRollout` | with the area *on*, a staff user without the grant gets the login page, a `SYSTEM_ADMIN` gets in; *off* = today; switching the area *on* is refused while fewer than two active `SYSTEM_ADMIN` grants exist; `set_rollout` (R1-8) still works when nobody can open the admin | none · area *off* | S |
| R4-7 | `feat(access): access requests with derived approvers` | R40, R66, R70 | `access/models.py` `AccessRequest(requester, preset or action, scope, reason, state ∈ open/approved/denied/expired/withdrawn, decided_by, decided_at, expires_at)`, `access/service/requests.py` (`approvers_for(preset_or_action, scope)` from the R66 rule, with one-level escalation), `access/views/requests.py` (request form from a 403 and, D44, a free form on "my access": a team or league the user can see, a preset, a reason; approver inbox with count badge, approve/deny with a note, "my access" page with own grants and requests), `expire_access_requests` command, `core/authz/drf.py` + `CanRequiredMixin`: a 403 carries `{action, scope}` so the UI can offer the request | approver sets for team, league and platform scope, including escalation when a team has no TM; first decision wins (concurrent approve → one grant); self-approval refused; duplicate open request refused; a 404 offers nothing; approval re-checks R66 and writes `RoleAudit`; requesting `SYSTEM_ADMIN` refused; expiry after 14 days; the 403 uses R1-1's shared detail; the free form offers only teams and leagues the user can see and never `SYSTEM_ADMIN` (D44) | additive · area `people` *off* | M |
| R4-8 | `feat(access): team join link` | R74, R40, R66, R70 | `access/models.py` `JoinLink(team, created_by, token hash, default preset, expires_at, max_uses, uses, revoked_at)`, `access/views/join.py` (create, list, revoke for the team's TMs and the league's LAs; a QR code rendered server-side as SVG; the join page: sign up with the person's own password or use the logged-in account, pick a preset, give a reason), reuses R4-2's account creation and R4-7's `AccessRequest`; rate limit per IP on the join page (D45) | join → new account + one open request, no grant; logged-in user → request only; expired, revoked or used-up link refused; preset outside the creator's R66 refused; a second open request for the same right refused (R70); approval grants through R4-7; `RoleAudit` for create, use and revoke; `/auth/register/` stays staff-only | additive · area `people` *off* | M |

### R5 · Non-public visibility (5 PRs, area `visibility`)

| PR | Title | R-ids | Files | Tests | Migration · rollback | Size |
|---|---|---|---|---|---|---|
| R5-1 | `feat(gamedays): draft gamedays visible to their league only` | R15, R19, R26, R49 | `GamedayQuerySet.visible_to(actor)` via `core.authz.scopes_for` (status ≠ `DRAFT` for everyone, drafts by grant/author), applied to the **object lookup itself** in `gameday_views` (`get_queryset`, so `retrieve`, `/api/gameday/<pk>/` and `/api/gamedays/<pk>/games/` go through it; replacing R0-3's staff/author filter); the ETag keeps R0-3's actor scope; `game_views` reads, `gamedays/views.py` list/detail, `journey/api/progress_views.py`, `league_manager/chat_agent/data_access.py` | anonymous never sees a draft or its games; a draft pk requested by anyone who cannot see it returns **404** (not 403, not an empty body) on every detail route; LA of B gets 404 for A's draft; public list byte-identical to the output after R0-3; queries +≤1 | none · area *off* | M |
| R5-2 | `feat(passcheck,teammanager): rosters and pass checks by grant` | R5, R36, R49 | `Playerlist`/`Player`/`PasscheckVerification`/`PlayerlistTransfer` querysets (the roster app's tables once it is the system of record, D53), `teammanager` views | TM sees own team; LA sees teams in SLT(league, season); transfer visible to both sides | none · area *off* | M |
| R5-3 | `feat(officials,designer,journey): personal data and private templates` | R37, R49 | `OfficialGamedaySignup`, license history, `gameday_designer/views_templates.py` (the template-library visibility, D56), `ScheduleTemplate` (`sharing`), `journey/views.py` | referee sees own signups; private template invisible to other leagues | none · area *off* | M |
| R5-4 | `test(access): generative isolation suite` | R53, R57, R58 | `access/tests/isolation/` parametrised from `scripts/tenancy_matrix.txt` | two leagues, one row each; every non-public list/detail route; runs with one league *on* and one *off*: the *on* league is isolated, the *off* league behaves as today | none · revert | M |
| R5-5 | `perf(gamedays): composite indexes for visibility queries` | R11, R54 | migrations: `Gameday(league, status, date)`, SLT through table | `EXPLAIN` of the five busiest querysets in the PR | additive · reverse | S |

### R6 · Frontend and offline (7 PRs)

| PR | Title | R-ids | Files | Tests | Migration · rollback | Size |
|---|---|---|---|---|---|---|
| R6-1 | `feat(ls-client): permissions module` | R60, R61 | `packages/ls-client/src/permissions.ts` (fetch `/api/me/permissions`, cache keyed by user + league) | vitest 100 %; forged client permission still 403 | none · revert | S |
| R6-2 | `feat(access): league switcher and active league` | R13, R59, R62 | `league_manager/templates/includes/site_header.html`, `access/views/switch.py` (POST only, session `active_league`), SPA boot payloads | switch clears caches; GET cannot switch (CSRF) | none · revert | M |
| R6-3 | `feat(templates): permission-driven menus` | R63 | 12 templates / 21 sites, `*/menu.py` (gamedays, passcheck, matchreport, journey, gameday_designer), `officials/selfservice/navigation.py:81,90` Sites listed: `gamedays/menu.py:19,35`, `gamedays/views.py:245`, `gameday_detail.html:18,48,133,145`, `gameday_list.html:16`, `league_table.html:51,141`, `officials/menu.py:31` (superuser → `officials.manage`). | per-role menu tests; no admin entry without a grant; an LA without `is_staff` sees the edit entry points; | none · revert | M |
| R6-4 | `feat(gameday_designer): replace useIsStaff` | R60, R63 | `gameday_designer/src/hooks/useIsStaff.ts`, `TemplateLibraryModal/*`, `ConfigView` drops `is_staff` | vitest per role; eslint 0 | none · revert | S |
| R6-5 | `feat(scorecard_v2): show refused ops and the active league` | R61, R64 | `scorecard_v2/src/offline/{outbox,sync}/`, UI notice | an op refused with 403 after a role change is shown with its game, kept for export, never replayed | none · revert | S |
| R6-6 | `feat(frontend,templates): request access where an action is refused` | R60, R70 | `packages/ls-client/src/permissions.ts` (reads the 403's `{action, scope}`), a shared "Request access" dialog in the SPAs, the Django 403 template, the approver badge in `site_header.html` | button only on 403, never on 404; dialog prefilled with the right and scope; badge count for approvers; vitest + template tests | none · area `people` *off* | S |
| R6-7 | `feat(scorecard_v2,passcheck,teammanager): request access on the gameday screens` | R70 | The gameday screens show "Request access" (R6-6's dialog, right and scope prefilled) instead of hiding an action the user lacks: `scorecard_v2` game start and scoring, the pass-check app (`passcheck/`), the roster page (`teammanager/`) (D44) | per screen: lacking the action shows the link, holding it shows the action, with the area *off* the screen is as today; vitest + template tests | none · area `people` *off* | S |
| R6-8 | `feat(gameday_designer): designer apply gate and config permissions` | R8, R45 | `gameday_designer/permissions.py`, `views_templates.py` (`apply`, `ConfigView`), `tests/test_template_apply_rbac.py` Per-template flags in the payload plus "owner OR" are a recorded follow-up (C-89). | both modes per role: owner, LA with and without `template.share`, team manager, `SYSTEM_ADMIN`, cross-league both ways, global sharing; config map per role; vitest + eslint `gameday_designer` | none · area *off* | S |

### R7 · Contract, audit, export (5 PRs)

| PR | Title | R-ids | Files | Tests | Migration · rollback | Size |
|---|---|---|---|---|---|---|
| R7-1 | `refactor: drop Permissions, UserPermissions, check_teammanager, PermissionHelper` | R9, R46 | `gamedays/models.py:384-412`, `gamedays/service/team_permission*.py`, migration. Needs R3-5 (teammanager views) | no caller left; the code goes, the tables stay read-only for one release | none · revert (tables still there) | S |
| R7-2 | `refactor: is_staff only as SYSTEM_ADMIN's admin gate` | R41, R45, R46 | remaining sites from the inventory, `is_superuser` bypasses included (`teammanager/views.py`, `officials/menu.py:31`, `dbaccess/views.py:27`); signal `is_staff ⇔ SYSTEM_ADMIN` | inventory test: `is_staff` and `is_superuser` only in seeds, tests, the signal and admin | data (flags `is_staff`) · revert | M |
| R7-3 | `feat(access): export_league` | R22, R51 | `access/management/commands/export_league.py` | manifest + row counts for two leagues; no foreign rows; personal data flagged | none · revert. May land any time | M |
| R7-4 | `test: security audit and 3-league k6 run` | R56 | `load-test-k6.js` (heavy, youth, light league), audit report | IDOR sweep of detail routes; p95/error rate vs stored baseline | none | M |
| R7-5 | `refactor,docs: drop the legacy permission tables; RBAC ADR, help topics` | R9, R46 | one release after R7-1: migration dropping `Permissions`/`UserPermissions`; `docs/topics/architecture/adr/`, in-app help | migration test; docs | **contract** · data from the release-old backup | S |

---

## 4. The first five PRs

Each one can be started by a fresh session from this section, master and `AGENTS.md`.

### R0-2 `fix(teammanager): call check_teammanager()`

- **Bug:** `teammanager/views.py:59` reads `if team == user.team and user.check_teammanager:`.
  The bound method is always truthy, so any user whose profile points at the team passes. The
  other call sites (92, 123, 149, 176) use parentheses.
- **Red test first** in `teammanager/tests/`: line 59 only sets `allow_button_view` for the
  template (the writes at 92–176 already call `check_teammanager()`). A user with
  `UserProfile.team == team` but without a `UserPermissions` "Teammanager" row gets
  `allow_button_view = False`; a team manager gets `True`. Add `assertNumQueries`.
- **Fix:** add `()`. No other change.
- **Equivalence:** intended diff only for that view's non-manager case (declare it in the PR).
- **Rollback:** revert. Size S.

### R0-4 `ci(rbac): tenancy coverage matrix over all models`

- **Script:** `scripts/check_tenancy_coverage.py`. It uses only the stdlib, like
  `check_app_boundaries.py`. It walks `*/models.py` with `ast`, collects concrete
  `models.Model` subclasses in every `**/models.py`, nested apps included (58 on `8d1e28b1a`; **62** on
  `c52db7b42`, since `league_manager/chat_agent/models.py` added 4) and
  compares them with `scripts/tenancy_matrix.txt`.
- **Matrix format:** one line per model, `app.Model | tenant path | visibility`:
  - the tenant path is `league`, `gameday__league`, `derived:slt`, `assignment` or `global`,
  - visibility is `public`, `non-public` or `mixed:<field>`, e.g. `gamedays.Gameday | league | mixed:status`.
- **Failures:** a model missing from the matrix, a matrix row with no model, or a
  `non-public`/`mixed` model whose tenant path is `global` without a `# reason`. A second check
  limits `connection.cursor()`, `.raw(` and `RawSQL` outside `*/migrations/` to the two
  allowlisted sites.
- **Tests:** `scripts/tests/test_check_tenancy_coverage.py` with fixture trees for each failure.
- **CI:** add it to the `scope_coverage` job, plus a mapping line in `.circleci/scope-mapping.txt`.
- **Rollback:** drop the step. Size S.

### R1-1 `feat(core): authz port and request context`

- **Why `core`:** `.importlinter` puts `core` at the bottom, and `gamedays`, `officials` and
  `passcheck` need to call `can()` without importing `access`. `access` sits in the second layer
  (next to `home`) because it imports `gamedays`, `officials` and `passcheck` models.
- **Files:**
  - `core/authz/context.py`: `_actor` and `_league` `ContextVar`s, `current_actor()`,
    `active_league()`, `authz_scope(actor, league)` (a context manager that restores the
    previous value through `Token`).
  - `core/authz/port.py`: `register_policy(fn)`, `can(actor, action, obj=None, league=None)`,
    `PolicyNotRegistered`. A system check fails at startup when no policy is registered, but
    only once a `LeagueRollout` row is not *off* (R1-8).
  - `core/authz/actor.py`: a frozen `Actor(user, official_id)` dataclass with no model imports.
  - `scopes_for(actor, action)` on the port: the league and team ids in which the actor holds the
    action, so `visible_to` querysets in `gamedays` and siblings of `access` can filter without
    importing `access`.
- **Tests:**
  - nesting restores the previous value,
  - an exception inside the scope resets the context,
  - `sync_to_async` sees the context,
  - a reused thread does not see a stale value,
  - `can()` without a registered policy raises.
- **Equivalence:** zero diffs (nothing is wired). **Rollback:** revert. Size S.

### R1-2 `feat(access): Grant, RoleAudit and the access app`

- **Models (`access/models/grant.py` and `access/models/audit.py`, layout as in the R1-2 row; D11 + D17):**
  - `Grant(user FK, preset null, action null, league FK null, team FK null, scope_key, created_at, created_by FK null)`.
    `preset` ∈ {`SYSTEM_ADMIN`, `LEAGUE_ADMIN`, `TEAM_MANAGER`, `SCOREKEEPER`} + `OFFICIALS_COORDINATOR` (D13, `sys`);
    `action` is a key of the catalogue in `access/actions.py` (R67).
  - Constraints:
    - exactly one of `preset` and `action` is set;
    - `CheckConstraint`s for exactly the three scope shapes: `sys` = both null; `league:<id>` = league set, team null; `team:<id>` = team set, league null;
    - presets fix their shape (`SYSTEM_ADMIN` → `sys`, `LEAGUE_ADMIN` → league, `TEAM_MANAGER`/`SCOREKEEPER` → team); an action's scope type must match its catalogue entry (checked in the manager, R67);
    - `UniqueConstraint(user, grant_key, scope_key)`, where `grant_key` is a non-null column derived in `save()` from the preset or the action. A constraint over the nullable `preset`/`action` columns would not hold on MariaDB, which permits duplicate NULLs (R2).
  - `scope_key` and `grant_key` are derived in `save()`. The manager overrides `bulk_create`/`update` so they
    derive them too.
  - `RoleAudit(actor, subject, preset_or_action, scope_key, action ∈ {grant, revoke}, at)` is written by
    the manager's `grant()`/`revoke()`, the only write API. The delegation rule (R66) lives in the
    kernel (R1-3); `grant()` calls it once R1-3 is in.
- **Catalogue:** `access/actions.py` (moved here from R1-3, because the grant checks need it): action
  keys, labels, scope types and the presets (R67).
- **Admin:** a read-only `GrantAdmin` on the main admin for `SYSTEM_ADMIN` (today: superuser). Grants
  are changed only through `grant()`/`revoke()`, which write `RoleAudit` and apply R66; admin
  `save_model`/`delete` and `queryset.delete()` are refused.
- **Wiring:** `access` in `INSTALLED_APPS` after `gamedays`. In `.importlinter`, `access` goes into
  `root_packages` and into the second layer (`home | … | dbaccess | access`).
- **Tests:**
  - each invalid shape is rejected by the DB (CI runs MySQL 8, `cimg/mysql`; production is MariaDB; both enforce `CHECK`),
  - duplicate `sys`/`league` rows are rejected,
  - `bulk_create` with a wrong `scope_key` is corrected or refused,
  - every grant and revoke writes a `RoleAudit` row,
  - `makemigrations --check`, and the migration reverses.
- **Equivalence:** an additive migration, so `ref` is unaffected; zero diffs. **Rollback:**
  `migrate access zero`. Size M.

### R1-3 `feat(access): kernel can() over grants, actions and predicates`

- **`access/actions.py`:** an `Action` enum with flags `public_read` and `platform`. It covers the
  §3.4 rows plus `game.score`, `game.assign_officials`, `game.release_lock`, `officials.manage`
  and `people.manage`. The catalogue itself lands in R1-2 (R67); R1-3 adds the rules.
- **`access/policy.py`:**
  - `grants_for(actor)` makes one query and caches it on the actor for the request. It returns
    the stored grants plus the derived grants from D11: `REFEREE` if `actor.official_id` or
    `Official.user` is set, `PLAYER` if `Person.user` is set.
  - `can(actor, action, obj, league)`:
    1. public-read short-circuit through an explicit per-model predicate map (`Gameday`: status ≠ DRAFT);
    2. deny anonymous;
    3. `SYSTEM_ADMIN` passes platform actions and acts as `LEAGUE_ADMIN` in `league`;
    4. any grant whose scope matches the object passes its rule.
  - It registers itself with `core.authz` in `AccessConfig.ready()`.
- **`access/predicates.py`:**
  - `league_of(obj)`: gameday → league; game → gameday.league; team → SLT(current season);
  - `team_of(obj)`, `officiating_team(game)`, `is_signed_up_official(actor, game)` (D30: via the game's gameday; only a signup created on or before the gameday's date, D43, by an official with a licence valid on that date, D47), `plays_on_gameday(team, gameday)` (D46), `is_completed(game)` (D46: `beendet` locks `game.score` to the LA and `SYSTEM_ADMIN`),
    `is_author(actor, obj)`.
- **Tests:** the full matrix parametrised from the §3.4 table, plus:
  - TM of X is denied on Y in the same league (F3),
  - the officiating team's TM may `game.score` its game and no other,
  - a referee via a Moodle-session actor may score and run the pass check only on gamedays they signed up for (D30),
  - a signup created after the gameday's date grants nothing; one created on or before it does (D43),
  - a team playing on the gameday (TM or scorekeeper) may score every game of it; a team not playing that day may not (D46),
  - a `beendet` game refuses `game.score` to the officiating team, playing teams and referees, and allows the LA and `SYSTEM_ADMIN` (D46),
  - a signed-up official without a licence valid on the gameday's date gets no rights (D47),
  - the R66 grant rules, with escalation attempts denied,
  - one query for any number of grants.
- **Equivalence:** zero diffs (no caller). **Rollback:** revert. Size M.

---

## 5. Traceability R1–R73 → PR

New requirements from the review: **R65** `game.score` is allowed for the officiating team's
`TEAM_MANAGER` and `SCOREKEEPER`, the game's `LEAGUE_ADMIN` and the officials signed up for the game's gameday (D30). **R66** delegation rule (D17, see review F4).

| R | Covered by | Note |
|---|---|---|
| R1–R3 | R1-2 | presets or single actions (D11, D17); presets SYSTEM_ADMIN, LEAGUE_ADMIN, TEAM_MANAGER, SCOREKEEPER, OFFICIALS_COORDINATOR |
| R4 | R0-4, R2-1 | |
| R5, R6 | R1-4, R5-2 | R6 unused (D2) |
| R7 | R2-2, R2-3, R2-6, R4-2, R4-4 | no email source (F6) |
| R8 | R1-3, R3-2, R3-8 | |
| R9 | R0-2, R3-5, R4-4, R7-1 | |
| R10 | R0-5, R3-5 | |
| R11 | R5-5 | |
| R12 | R0-4 | reworded (X6) |
| R13–R15 | R1-3, R1-7, R6-2 | sources: URL kwarg, token header, session (X7); R14 conflicts in R1-7 |
| R16 | — | **dropped** under D12: no manifest; public routes read published rows |
| R17, R18 | R1-1, R1-7 | SSE needs no tenant: the stream is public |
| R19 | R5-1…R5-3 | `visible_to(actor)` instead of raising managers (D12) |
| R20, R21 | R5-4, R3-1 | **SQL inspection dropped** (F16); detection by suite + view check |
| R22 | R7-3 | commands are platform operations (F18) |
| R23 | R0-4 | |
| R24 | — | **dropped** with R16 |
| R25, R28, R30, R50 | — | **deferred** (F17) |
| R26 | R5-1 | |
| R27 | R1-6 | |
| R29 | R5-1, R5-4 | snapshot ETag parity |
| R31 | R3-1 | |
| R32–R37 | R1-2, R1-3, R3-x | R36 per D32, R37 per D30 |
| R38 | R3-7 | |
| R39 | R3-4 | |
| R40 | R1-2, R4-1 | |
| R41–R45 | R1-8, R2-4, R2-5, R3-x, R5-x, §2.1 | one switch for all leagues, stored per league and area (D33); R43 gate = 0 widening across all leagues (X1) |
| R46 | R7-1, R7-2 | `is_staff` ⇔ `SYSTEM_ADMIN` (D14) |
| R47, R48 | R1-2, R3-2, R4-5 | D5: `SYSTEM_ADMIN` writes in a league carry an `AuditEvent` (R3-2); its cross-league view is the main Django admin, `SYSTEM_ADMIN`-only (D14); D24 sampling and retention (R4-5) |
| R49 | R5-1…R5-4 | 404 invisible / 403 visible (X3) |
| R51 | R7-3 | independent of the flags |
| R52 | R3-9, R4-3 | |
| R53, R57 | R5-4 | |
| R58 | R3-4 | projector ignores a forged payload league |
| R54 | R1-3, R1-6, R5-1 | |
| R55 | R0-4, R3-1, R5-4 | |
| R56 | R0-6, R7-4 | baseline captured in R0-6 |
| R59–R63 | R6-1…R6-4 | |
| R64 | R3-4, R6-5 | generalised to "refused after a role change" (F9) |
| R65, R66 | R1-3, R3-4, R4-1, R4-2 | new (D18, D17); R65's referee part per D30 (gameday signup) |
| R68 | R1-8, §2.1 | new (D33): rollout switch, stored per league and area, flipped in one step |
| R70 | R4-7, R6-6, R6-7 | new (D34, D44): access requests with approvers derived from R66, also without a 403 |
| R74 | R4-8 | new (D45): team join link |
| R69 | R4-6 | new (D33): Django admin needs a `SYSTEM_ADMIN` grant |
| R67 | R1-2, R1-3 | new (D17): action catalogue and presets |
| R71 | R1-3, R3-5 | new (D35): `passcheck.run` for the officiating team |
| R72 | R1-3, R3-2 | new (D36): the author edits their own gamedays |
| R73 | R1-3, R4-3 | new (D40): `team.manage` for the LA |

**v1 → v2.**

- Kept, renumbered:
  - P0-1→R0-1, P0-2→R0-4;
  - P1-1→R1-1, P1-3→R1-2, P1-4/P1-5→R1-3/R1-4, P1-9→R1-6;
  - P2-1…P2-3 and P2-5→R2-1…R2-4, P2-8→R2-5, P2-4→R2-6;
  - P3-3→R5-5, P3-1→R5-4, P3-12→R7-3;
  - P4-1→R3-2, P4-2→R3-4, P4-3→R3-7, P4-4→R3-5, P4-5→R3-6, P4-6→R3-8/R3-9;
  - P5-4→R3-1;
  - P6-1…P6-5→R6-1…R6-5;
  - P7-1, P7-2, P7-4, P7-5→R7-1, R7-2, R7-4, R7-5.
- Dropped: P0-3 (folded into R0-4), P1-2, P1-6 (partly into R6-2), P1-7, P1-8, P2-6, P2-7 (into
  R3-9), P3-2, P3-4…P3-11 (replaced by R5-1…R5-3), P4-7, P4-8 (→ R4-3), P4-9 (into R5-4),
  P5-1…P5-3, P7-3.
- New: R0-2, R0-3, R0-5, R0-6, R0-7, R1-5, R1-7, R1-8, R3-3, R3-4 (game scoring), R4-1…R4-8, R6-6, R6-7.

---

## 6. Code drift on `8d1e28b1a`

v1's C1–C13 are re-checked here. "Still" means it still holds at `8d1e28b1a`.

| # | Finding on `8d1e28b1a` | Effect |
|---|---|---|
| C1 | Still. `.importlinter` layers: `league_manager` / `home \| matchreport \| journey \| teammanager \| share \| scorecard \| scorecard_v2 \| accounts \| dbaccess` / `passcheck \| officials` / `liveticker` / `league_table \| gameday_designer` / `gamedays : gameevents` / `core` | Port in `core/authz`, implementation in `access` (second layer) |
| C2, C3, C4, C5 | Still (requirements unchanged) | X1, X7, R7-3, D4 |
| C6 | `is_staff`: **144** matching lines in **43** files on `2e67a21d2` (2026-12-07), test modules and migrations excluded — `git grep -n is_staff <ref> -- '*.py' \| grep -vE "tests?/\|tests?\.py\|migrations/"` (`-l` for files; keep the filter **unanchored**, because `git grep` prefixes each path with `<ref>:` and a `(/tests?/)` alternative then never matches the root-level `tests/` directory). Counting **occurrences** with the requirements' `rg -o` instead gives **173** in **45** files on the same ref — quote the metric, not just the number. Templates **21** sites in **12** files; frontend `useIsStaff` **7**. Top files: `officials/views.py` 18, `officials/api/serializers.py` 18, `matchreport/views.py` 8, `gamedays/views.py` 7, `passcheck/service/passcheck_service.py` 6, `officials/selfservice/views/external.py` 6, `gamedays/service/team_permission.py` 6, `core/serializer_utils.py` 6. The old 168/42 reproduces on neither metric at `a34514c7a` (this table's stated ref: 170 occurrences / 36 files, 141 matching lines / 34 files), so it is dropped; the requirements' 144/30 is an earlier occurrence count and is labelled as such in §2. R0 entry runs both commands and records both numbers | R3/R6 sizing |
| C7 | `StaffOnlyMixin` → `gamedays/season_rollover_views.py:33`, **6** subclasses; device lock → `gamedays/api/game_device_views.py:115`; `can_release_lock` → `game_views.py:371`; `_check_gameday_mutation_permission` → `gameday_views.py:73` (publish 359, auto-assign 433, results `result_views.py:100,137`) | R2-5, R3-2, R3-4 paths |
| C8 | `team_for_user` username fallback at `home/service/home_service.py:143`, **duplicated** in `build_context` at 155; chat-agent stack superseded by #2701–#2708 (#2706 edits `team_permission.py`) | R3-9, F10 |
| C9 | Still: `UserProfile.firstname/lastname` 20, `Person` 50, `UserProfile.user` is a FK (several profiles possible). New: `Official.external_id` unique, **no email** | R2-3 |
| C10 | Still | D14 |
| C11 | Still; the stage exists on `servyy-test.lxd` and is reachable on request from the laptop, so an agent session asks a laptop agent to run it | §2 equivalence |
| C12 | 15 commands (list in the review), **50** admin registration sites, **58** concrete models (not 59), **2** raw-SQL sites outside migrations. On `c52db7b42`: **16** commands (`chat_copilot_worker`), **62** models (`league_manager/chat_agent/models.py`), `is_staff` 173 occurrences in 45 non-test files | R0-4 |
| C13 | Still live: `teammanager/views.py:59` | R0-2 |
| C14 new | Game writes are gated by authentication only — most carry no permission class (DRF's `IsAuthenticatedOrReadOnly` default), `GameScoreAPIView.put`, the device lock and the summary/roster reads carry a bare `IsAuthenticated` — so any authenticated account writes events, gamelog (post and delete), setup, score (`GameScoreAPIView.put`), possession, halftime, finalize, officials. `POST /api/gamedays/` is `GamedayViewSet.create`, which only needs a login; the viewset is `AllowAny` over all gamedays, drafts included. The API class `GamedayCreateView` (`gameday_views.py:347`) is not routed. `PasscheckRosterAPIView.put` lets any account rewrite any roster | R0-3, R0-5, R3-4 |
| C15 new | Referees are identified by the Moodle session key only (`officials/identity.py:13`, `MOODLE_LOGGED_IN_USER`) | D11, R1-3 |
| C16 new | `officials/selfservice/` is a package; predicates in `policy.py` (32, 44, 94, 112), staff UI in `navigation.py:81,90` | R3-6 |
| C17 new | `home/service/cards/providers.py`: Team → Official → Staff ("Liga-Verwaltung", 618) → Guest | R3-9, R6-3 |
| C18 new | The only backend source of `is_staff` for SPAs is `/api/designer/config/` (`gameday_designer/views_templates.py:485-503`); `/api/auth/user/` returns id, username, email | R1-6, R6-4 |
| C19 new | `journey_dashboard/` is a frontend app; the journey API is `IsAuthenticated`, the dashboard view staff-only (`journey/views.py:177`) | R3-9 |
| C20 new | New gates since v1: OpenAPI schema + generated `ls-client` types, size budget, radon E, props budget, frontend boundaries, event literals | every PR |
| C21 new | No `EXCEPTION_HANDLER`, no request-id middleware (`settings/base.py:207-214`) | R28 deferred |
| C22 new | `Gameday.status` ∈ DRAFT/PUBLISHED/IN_PROGRESS/COMPLETED; the public predicate is "≠ DRAFT", not "== PUBLISHED" | R1-3, R5-1 |

## 7. Ordering and parallel work

- **The remediation is finished.** Phases 0–7, 3b (#2729) and 8 (#2730) are closed, so no
  remediation stack competes for the RBAC seams. The roadmap's "Next: 3b ∥ 8" line on master is
  stale.
- **What runs in parallel:**
  - R0-6 lands first, on the pre-R0 commit; then R0-2 … R0-5 and R0-7 run in parallel with R1-1 and R1-2.
  - R1-4 needs only R1-1 and lands **before** R1-3, which uses `current_season`; R1-3 also needs
    R1-2's catalogue.
  - R1-5 and R1-7 follow R1-3; R1-6 follows R1-7 (`/api/me/permissions` needs the active league).
  - R2-1, R2-2 and R2-3 run in parallel once R1 is in.
  - R3 runs one stack per app after R2-5 (all switched *off*; the pre-season rehearsal comes after R0–R6, D55):
    R3-2/R3-3 first, R3-4 early because it is the riskiest, R3-5…R3-9 in any order.
  - R4 runs in parallel with R3-5…R3-9 once R3-2 and R3-3 are on, and R5 per app after that
    app's R3 PR.
  - R6-1 can start right after R1-6.
  - R7-3 can land at any time.
- **The critical path** is R1-1 → R1-2 → R1-4 → R1-3 → R1-8 → R2-4 → R2-5 → R3-2 → R4-1 →
  R4-2 → R5 and R6 complete → pre-season rehearsal on the stage (*shadow*, then *on*, D55) → go-live (all *on*) before the first gameday, which runs hot → R4-4's switch between seasons. R1-8 lands
  before any R3 PR, because every R3 PR routes through `decide()`. Its result is that league admins run their league with personal accounts.
- **Season timing:** the go-live on a weekday before the season's first gameday, which runs hot (D55, §2.1); `team-accounts` only between seasons.
- **Open PRs:** whichever of the chat-copilot stack (#2701–#2708) and R3-9 merges second adapts.
  Passcheck v2 (#2114, draft since October) gets R3-5's rules if it revives.

## 8. Risks

| Risk | L · I | Mitigation |
|---|---|---|
| Field scoring breaks when `scoring` goes *on* | M · H | `game.score` for the officiating team; R2-5 shadows the game write path, so the rehearsal covers it; go-live before the first gameday, which runs hot with standby (D55); rollback per league and area (§2.1) |
| Staff over- or under-granted | H · H | Reviewed CSV per league; widening vs narrowing; `is_staff` untouched until R7-2 |
| Staff keep global power in leagues that are *off* | H · M | By D7 and D33, `is_staff` keeps deciding in every league that is *off*. A league that is *on* ignores it (except `SYSTEM_ADMIN`). The global `/admin/` is closed to non-`SYSTEM_ADMIN`s by R4-6 at the go-live; list the remaining `is_staff` holders before it |
| Two rule sets live at once | M · M | One `decide()` helper at every choke point; the R3-1 view check; the generative suite runs with one league *on* and one *off* (the rollback state); R7 removes the legacy branch |
| One switch hits every league at once | M · H | No pilot (Chris, 2026-12-07: there is no test league). The pre-season rehearsal covers every league and role (D55); 0 widening disagreements before the go-live; go-live on a weekday before the first gameday, which runs hot with standby; rollback per league and area within one request; a notice to all league admins a week ahead |
| A signed-up referee can score every game of the gameday | M · M | Accepted by Chris (D30): signups are the referee's identity today. Every scoring write is audited with the actor; the league admin removes a wrong signup, which ends the rights at the next request; the shadow part of the rehearsal (D55) reports scoring writes by signed-up officials of other leagues |
| Invitations cannot reach people at scale | M · H | D20 has no mail backend yet; R4-2 adds a pending list with copy and regenerate; R4-4 per league only when every team has an accepted TM and every officiating team a scorer; a production mail backend is a named prerequisite before the first league's team accounts retire, or this risk is accepted in writing |
| Approvers learn of a request only in the app | M · M | Accepted by Chris (2026-12-08): no mail or push; the approver sees the badge (R4-7, R6-6) when they next open LeagueSphere. Fallbacks on a gameday: team accounts keep working until R4-4, rollback per league and area |
| A request nobody answers is not escalated | M · M | Accepted by Chris (2026-12-08): D34 escalates only when a level has no holder, not after a timeout. A `SYSTEM_ADMIN` can always grant directly (R4-1) |
| The request flow is first used for real on a gameday | L · M | Accepted by Chris (2026-12-08): `people` has no legacy path, so the shadow part of the rehearsal does not exercise it (the dress rehearsal with everything *on* does, D55); R4-7, R4-8 and R6-7 are proven by their tests only |
| No scorer at the field after team accounts retire | M · H | R4-4 gate: every officiating team has an accepted person holding `game.score`; fallback on match day: the league admin scores, or `retire_team_accounts --reactivate --team` for one team |
| Operator locked out of the rollback | L · H | `SYSTEM_ADMIN`s seeded from the CSV (R2-4); the `admin` area refuses to go *on* with fewer than two; `set_rollout` works on the server without the web admin (R1-8) |
| Team managers locked out at R4-4 | M · H | Retirement per league only after every TM of that league accepted an invite; reversible command |
| Escalation through role management | M · H | R66 delegation rule in the kernel; access requests approved only through the same rule (R70); tests for every escalation path; audit |
| Request spam or social engineering | M · L | One open request per right and scope; reason required; approver sees the requester's current grants; 14-day expiry; audit |
| Visibility queryset forgotten on a new view | M · M | R3-1 view check, R5-4 generative suite over the coverage matrix |
| Offline ops refused after enforcement | M · M | 403 terminal and visible (R3-4, R6-5) |
| Equivalence runs need Chris's machine | M · L | The stage exists (2026-12-07) but not on the agent machine; each rollout step lists its intended diff so Chris can run the check there; additive migrations keep the shared DB valid |
| Decisions stall | H · M | R0 and R1-1/R1-2 need none; each decision has a default |

## 9. Changes to the requirements document

**Applied in the decision session (2026-12-06/07)**, directly in the requirements document; each
changed requirement is marked there. The list below is the record of what changed. The review
lists the reasons.

- **§3.1:**
  - R2/R3/§3.1.2: three stored roles (four with D13); `REFEREE` and `PLAYER` are derived (D11).
  - R7: no email source, `Official.external_id` only.
  - R12 wording (X6).
- **§3.2:**
  - R13 sources (X7);
  - R16, R21 (SQL half) and R24 dropped (D12);
  - R19 becomes "`visible_to(actor)` on non-public sets";
  - R22 limited to export.
- **§3.3:** R25, R28, R30's sunset and R50 deferred.
- **§3.4:**
  - add R65 (`game.score`) and R66 (grant matrix);
  - a scorekeeper row in the matrix;
  - X9 scope for unmasked names.
- **§3.5:**
  - R43 gate (X1);
  - R46 → `is_staff` ⇔ `SYSTEM_ADMIN`.
- **§3.6:** R47 sampling and retention; R48 per D5; R51 independent of the flags.
- **§4:** add D10–D15; record the answers.
- **§5:** replace §5.1 with the `core/authz` + `access` split; replace §5.3/§5.4 with visibility
  querysets; fix §5.6 to work on grants and actors.
- **§6:** phases follow this plan (R0–R7).
- **§7:** baselines for R11 and R56.
- **B1, B8, B12, B14–B16:** the `8d1e28b1a` counts from §6.

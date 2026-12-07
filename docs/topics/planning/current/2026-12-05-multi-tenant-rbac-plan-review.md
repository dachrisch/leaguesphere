# Multi-tenant RBAC: plan review

| | |
|---|---|
| **Status** | Review, for Chris. Decisions are being taken: [§6](#6-decided-in-the-decision-session) lists what is decided, [§5](#5-open-questions) what is still open |
| **Date** | 2026-12-05 |
| **Reviewed** | [Requirements (R1–R64, D1–D9)](./2026-11-27-multi-tenant-rbac-requirements-and-plan.md), [business design](./2026-12-01-multi-tenant-rbac-business-design.md), [implementation plan v1 (55 PRs, `a34514c7a`)](./2026-12-01-multi-tenant-rbac-implementation-plan.md), [2026-02-25 proposal](../history/2026-02-25-multi-tenant-rbac-thesis-implementation-proposal.md), epic [#2594](https://github.com/dachrisch/leaguesphere/issues/2594), customer issue [#2641](https://github.com/dachrisch/leaguesphere/issues/2641), PR [#2601](https://github.com/dachrisch/leaguesphere/pull/2601) (no review comments yet) |
| **Grounded in** | `origin/master` `8d1e28b1a` (release 6.8.0, 2026-12-05). Every path and count below was re-measured there |
| **Result** | The [implementation plan](./2026-12-01-multi-tenant-rbac-implementation-plan.md) is rewritten in place as v2 (45 PRs, phases R0–R7); after the decision session, two review passes, D33, D34 and Chris's confirmation round (2026-12-07) it has 52 PRs |

## Suggested decisions — read and veto

A one-page visual overview of the plan for approval: [RBAC plan overview](https://claude.ai/artifact/MPX5m8SA8WxzfWmFckf3hG) (private to Chris until he shares it).

**Decided with Chris (2026-12-06):** D11 three stored roles, referee/player derived · D16 the actor
is user + Moodle official · D12 visibility querysets, not raising managers · D14 no Django admin for
league admins · D17 grants are presets or single actions with one delegation rule · D18 a
`SCOREKEEPER` preset for the officiating team · D19 the kernel matches grants to objects · D15 gate
API gameday creation now · D10 current season = newest season with an SLT row · D13
`OFFICIALS_COORDINATOR` preset · D7 reviewed seed CSV, `is_staff` untouched · D8 SLT dedupe +
constraint.

**Decided 2026-12-07 (D33): build everything dark, then switch on in one step.** No pilot (there
is no test league): after one silent test weekend with every league in *shadow*, every league and
area goes *on* together; the switch stays stored per league and area so a rollback stays small
(plan v2 §2.1). This adds the rollout switch (R1-8) and the admin grant gate (R4-6).

**Decided 2026-12-07 (D34): access requests.** A refused user requests the right in one click;
approvers are everyone who could grant it under the delegation rule (R4-7, R6-6); requests expire
after 14 days, one open request per right.

**Confirmed by Chris on 2026-12-07: every decision that changes user behaviour.** He went through
them one by one and confirmed D10 (forward-only override), D20, D21, D22, D25–D29, D31, D32, D34's
details and the admin gate as suggested, and changed three:

- **D15:** API gameday creation stays open for **staff and anyone who has authored a gameday
  before**, until the `gamedays` area is *on* (suggested: staff only).
- **D30:** referee rights come from the **gameday signup**: a signed-up official may score and
  run the pass check on every game of that gameday (suggested: per-game assignment with
  provenance). Plan R2-7 (`GameOfficial.assigned_by`) is dropped: **52 PRs**. The risk that a
  signed-up official can score every game of the day is accepted and in plan §8.
- **D33:** **no pilot, everything in one switch** (suggested: a pilot league, area by area).

D25–D27 still go to the league admins (Q19).

**Still suggested, awaiting Chris's veto** (technical; none changes what users see). Details and
alternatives: requirements, [suggested decisions](./2026-11-27-multi-tenant-rbac-requirements-and-plan.md#suggested-decisions).

| D | Suggestion |
|---|---|
| D2 | Team scope derived from `SeasonLeagueTeam`; no `home_league` |
| D3 | Everything public today stays public and anonymous; public routes read published rows |
| D4 | Cross-league aggregations are ordinary public queries; bridges are authorization inputs only |
| D5 | `SYSTEM_ADMIN` enters any league as admin, every write there audited; no god-mode header; few admins (2FA is a separate project) |
| D9 | Stay on MariaDB |
| D23 | Defer nested routes, error envelope, route sunset, per-tenant throttles; `--league` only for `export_league` |
| D24 | Denials sampled once per actor/route per 10 min; retention 12 months (grants) / 90 days (denials) |

## 1. Verdict

The requirements are thorough on isolation, but they do not cover what [#2641](https://github.com/dachrisch/leaguesphere/issues/2641)
is about. The customer problem is that league staff need global `is_staff` power, or a central
operator, to run their own league. That is a **write-authorization and self-administration**
problem. About half of the 55 PRs build generic read-isolation machinery instead: tenant-scoped
default managers that raise without a context, a route manifest, a SQL-inspecting enforcement
middleware, nested `/api/leagues/<slug>/` routes and per-tenant throttles. Most LeagueSphere data
is public once it is published, so this machinery protects little and is the riskiest part to
build. Meanwhile three things the leagues need have no PR at all:

- a way for a league admin to appoint and remove people,
- personal logins to replace shared team accounts,
- a place where a league configures itself without the global Django admin.

The plan also misses two facts about today's code that change the role model:

- **Any logged-in account can write to any game.** That covers scorecard events, game setup,
  finalize, possession, halftime and officials, and `POST /api/gamedays/` too. Games are scored
  by the *officiating team* (`Gameinfo.officials` is a `Team`). The role matrix gives result entry
  to `LEAGUE_ADMIN` only, so as written it would stop every game from being scored at the field.
- **Referees are not Django users.** They sign in through Moodle, and the only link to an
  `Official` row is a session key (`officials/identity.py`). A `REFEREE` `UserRole` row on a
  Django user cannot represent today's referees.

**Recommendation.** Keep the thesis grain (13 leagues), the five roles and the migration ladder.
Re-cut the work so that it delivers league-scoped write authority and self-administration first,
and protects only the data that is not public: drafts, rosters and pass checks, officials'
personal data, private templates. Use visibility querysets for that, not default managers that
raise without a tenant. The [v2 plan](./2026-12-01-multi-tenant-rbac-implementation-plan.md) does
this in 45 PRs. Three of its first five PRs (R0-2, R0-4, R1-1) need no decision; R1-2 needs only D11.

## 2. Findings

Severity: **H** blocks correctness or security, **M** costs rework, **L** is a wording or
consistency fix. "Evidence" paths are on `8d1e28b1a`.

### 2.1 Security and authorization

| # | Sev | Finding | Evidence | Recommendation |
|---|---|---|---|---|
| F1 | **H** | **Any authenticated account can write to any game, and can create gamedays through the API.** The game write views set no `permission_classes`, so they fall back to `IsAuthenticatedOrReadOnly`. Only the device lock stops a second writer. The requirements' baseline (B5) calls this "any logged-in user can attempt any write; only object checks stop them". For game writes there is no object check at all. | `gameevents/api/views.py` `GameEventsAPIView.post`; `gamedays/api/game_views.py` `GameLogAPIView.post`, `GameSetupCreateOrUpdateView`, `GamePossessionAPIView`; `game_device_views.py` halftime/finalize; `result_views.py` `GameOfficialCreateOrUpdateView`; `gameday_views.py:347` `GamedayCreateView`; `settings/base.py:211` | Fix gameday creation now (R0-3: the same staff gate the HTML create view has, after a data check). Gate game writes on the new `game.score` action in R3-4. Settle D15 if you want an interim hardening before that. |
| F2 | **H** | **The matrix has no scorekeeper.** "Enter / correct results" is `LEAGUE_ADMIN` only. At the field the officiating team scores the game with its team account (`Gameinfo.officials → Team`). The business design asks this as admin question 1, but neither the requirements nor the plan resolves it. | `gamedays/models.py` `Gameinfo.officials`; requirements §3.4 matrix; business design "Questions for the league admins" 1 | Add the action `game.score`. It is allowed for the officiating team's `TEAM_MANAGER` (object scope: `obj.officials`), the game's `LEAGUE_ADMIN` and an assigned official. Add a requirement R65 for it. |
| F3 | **H** | **Kernel sketch loses the object binding.** `roles_in_tenant()` returns a set of role *names*. A `TEAM_MANAGER` of team X in league A then holds "TEAM_MANAGER in A" and passes `roster.edit` for team Y in A, unless every predicate looks the grant up again. | requirements §5.6 | `can()` works on **grants** (`role`, `league_id`, `team_id`), and each rule matches the grant's scope against the object. Test: the TM of X is denied on Y in the same league. |
| F4 | **H** | **No grant matrix, so roles can escalate.** Nothing says who may grant which role. A league admin could grant `LEAGUE_ADMIN` in another league, or a `TEAM_MANAGER` role for a team outside their league, or grant themselves anything. | requirements R40 (audit only); business design "Gets the role" column | Add R66, a grant matrix. `SYSTEM_ADMIN` grants `LEAGUE_ADMIN`. `LEAGUE_ADMIN` grants `TEAM_MANAGER` only for teams that are in `SeasonLeagueTeam(league, current season)`, and grants `LEAGUE_ADMIN` in their own league only if D14 allows it. Nobody grants to themselves. The last league admin of a league cannot be removed. Every grant and revoke goes through `can()` and `RoleAudit`. |
| F5 | **H** | **`is_staff` for league admins opens the whole Django admin.** D7 in plan v1 sets `is_staff` for `LEAGUE_ADMIN`. Django admin then lets them in, and each of the **50** registrations is guarded by global model permissions, `auth.User` included where perms allow. P4-8 tries to convert all 50 to `TenantModelAdmin`. | `*/admin.py` (50 registration sites); plan v1 D7, P4-8 | Keep `is_staff` for `SYSTEM_ADMIN` only. League self-configuration gets a separate `AdminSite` at `/league-admin/` that registers only the league-owned config models through a tenant-filtered base (R4-3). The main admin stays platform-only and needs no conversion. |
| F6 | **H** | **Referees have no Django account.** Officials sign in through Moodle; `acting_official_id(request)` reads one session key. The `REFEREE` role row, `Official.user`, R37 and the obfuscation rules all assume a Django user. Matching sources for R7 also need care: `Official.external_id` exists and is unique, but `Official` has no email field. | `officials/identity.py:13`, `officials/constants.py:19`, `officials/models.py:20-26` | The kernel takes an **actor** (`user` plus `acting_official_id`), not a user. `REFEREE` is derived from the acting official or `Official.user`, not stored (D11). R7 drops "email" as a matching source unless one is added. |
| F7 | **M** | **God mode is weaker than the business design says.** `SYSTEM_ADMIN` can enter every league as an admin (R15, §5.6), so a stolen platform login *can* read every league, one league at a time. The `X-LeagueSphere-God-Mode` header is something the token holder sets themselves. It is an audit marker, not a control. The business design says "one stolen admin login cannot quietly copy every league's data", which is not true. | requirements R15, R48, §5.6; plan v1 D5; business design decision 5 | Simplify D5. Audit every `SYSTEM_ADMIN` write inside a league. An "all leagues" view is an explicit, audited route, not a header. Drop the claim from the business design, and keep a small number of `SYSTEM_ADMIN`s with 2FA as the real control. |
| F8 | **M** | **Auditing denials can flood the table.** R47 writes a row per 403. A script that loops on a forbidden URL turns that into one DB write per request. R47 also names no retention, and audit rows hold personal data. | R47 | Rate-limit or sample denial rows per actor and route. Set a retention period (e.g. 12 months for role changes, 90 days for denials) and add it to the privacy notes. |
| F9 | **M** | **Once writes are enforced, offline replays meet 403s.** R64 guards against a tenant switch, which is rare. The common case is an op queued before a role was revoked or a game reassigned. The sync engine treats `status === 0` as "retry". What it does with a 403 is not pinned. | `scorecard_v2/src/offline/sync/retry.ts`, `conflict.ts`; requirements R64 | Before R3-4 flips, pin with a test that a 403 is terminal: the op is shown to the user and never retried in a loop. Namespacing IndexedDB per tenant (R61) is optional. The outbox is keyed by game, and the game implies the league. |
| F10 | **M** | **The open chat-copilot stack adds its own permission logic.** #2706 adds "permission-scoped live data views": drafts for author or staff, own team through `team_permission.py` (`manages_team`). The old chat-agent stack (#2646–#2654) that plan v1 cites is closed and superseded by #2701–#2708. | `gh pr view 2706` (touches `gamedays/service/team_permission.py`, `league_manager/chat_agent/data_access.py`) | Whichever lands second adapts. Once R1-3 exists, `chat_agent/data_access.py` calls `can()`. Until then it keeps the `is_staff`/author rule, and R2-5 wires the shadow comparator into it. |

### 2.2 Gaps against #2641 (self-managed leagues)

| # | Sev | Finding | Recommendation |
|---|---|---|---|
| F11 | **H** | **There is no role-administration surface.** "Manage its own people" is #2641's second outcome. Plan v1 has `/api/me/*`, a shadow comparator and Django admin, but no screen where a league admin appoints or removes a team manager or co-admin. | Add phase R4 (self-administration): role management for league admins (R4-1), invitations (R4-2), a league admin site (R4-3), team-account retirement (R4-4) and an audit view (R4-5). |
| F12 | **H** | **There is no path from shared team accounts to personal logins.** The business design calls this "the largest change for users" (stage 4). No PR creates the personal accounts, sends invitations or retires a team account. `RegisterAPI` is staff-only today. | R4-2 adds an invitation flow: the league admin invites by email, Django's password-reset token sets the password, and the `TEAM_MANAGER` grant is pending until the invitation is accepted. R4-4 retires team accounts per league behind a flag. |
| F13 | **M** | **"Onboard and configure itself" has no surface.** Rulesets, tie-breaks, eligibility rules, league season config and team point adjustments are edited in the global Django admin today. | R4-3, the league admin site (see F5). |
| F14 | **M** | **The officials department is cross-league.** `offd` sees referee names in every league and runs license checks and the Moodle report (`officials/views.py:588, 604`). Neither of the five roles fits. Business-design question 2 asks about it but leaves it open. | D13: a narrow platform role `OFFICIALS_COORDINATOR` (scope `sys`) that holds only `officials.manage`, instead of `LEAGUE_ADMIN` in all 13 leagues or `SYSTEM_ADMIN`. R32 requires an ADR for it. |

### 2.3 Design and over-engineering

| # | Sev | Finding | Recommendation |
|---|---|---|---|
| F15 | **H** | **Default-scoped managers would hit every public page.** R19 makes a tenant-aware manager raise when no tenant is set. The public gameday list, league tables, officials list, share widget, liveticker, game-progress page and snapshot all read gamedays across leagues, anonymously and without a tenant. Each would need `unscoped()`, so R20's "greppable and rare" cannot hold. Reverse related managers inherit the default manager, so `gameday.gameinfo_set` from a public serializer raises too. | D12: no default-scoped managers. Each non-public model set gets a `visible_to(actor)` queryset method: published rows for everyone, other rows by grant. The generative isolation suite (R53/R57) checks every list and detail route that serves those models. |
| F16 | **M** | **The SQL-inspecting enforcement middleware (R21) is the most fragile item.** It inspects every statement through `connection.execute_wrapper` and needs a spike (S2) just to find out whether it is usable. It cannot tell "public read of published rows" from a leak. | Drop R21's SQL half. Keep detection in tests: the isolation suite plus R31's view-declaration check. |
| F17 | **M** | **Nested routes (R25), the flat-route sunset (P7-3), the error envelope (R28) and per-tenant throttles (R50) have no consumer.** `/api/snapshot/` is the only public API, and the SPAs are first-party. A flat route can resolve its league from the object (R26). Snapshot rebuilds already have per-scope control. | Defer R25, R28, R30's sunset part and R50 to a follow-up, and record the deferral. R26 stays. |
| F18 | **M** | **R22 (`--league` for every command) does not fit the 15 commands.** None of them is a tenant-scoped user action. They are platform operations run by the operator: seeds, purges, projection rebuilds, DB users. | Keep R22 for `export_league` only. The projector already derives everything from the game; no gameevents code reads a league from the payload (verified). |
| F19 | **M** | **Keeping `REFEREE` and `PLAYER` as stored rows duplicates the identity links.** A `REFEREE` row says nothing that `Official.user` or the Moodle session does not already say, and the two can drift apart. | D11: store only `SYSTEM_ADMIN`, `LEAGUE_ADMIN` and `TEAM_MANAGER`. `REFEREE` and `PLAYER` are derived roles. The five roles of the thesis are unchanged. |
| F20 | **M** | **"Active season" is undefined.** `TEAM_MANAGER` scope (R36), team visibility (R5) and the team-create rule all use "the active season", but `Season` has no dates and is global (B2). | D10: the current season is the newest `Season` with a `SeasonLeagueTeam` row for that league, and a league admin can override it. One function owns this, `gamedays.service.season.current_season(league)`. |
| F21 | **M** | **P2-6 changes authority during the shadow stage.** Setting `is_staff` from roles while `is_staff` still decides makes every role edit, and every row the seed missed, a real authority change before enforcement. | Keep `is_staff` authoritative and untouched until R7-2. Dual-write means only "the seed and every later grant create `UserRole` rows". |
| F22 | **M** | **Equivalence and migrations conflict.** The roadmap's migration caveat says the shared-DB equivalence stage cannot judge a phase that changes the schema. Plan v1 still claims "zero diffs" for six migration PRs. | Expand/contract rule. Every RBAC migration until R7 is additive: new tables, nullable columns, the SLT dedupe plus constraint. `ref` keeps working on the shared DB, and only R7-1 contracts. Confirm the agent stage still exists ("keep until Phase 5"). Phases 3b and 8 used it. |
| F23 | **L** | **55 PRs is the wrong cut, not the wrong number.** The sizes are good (S/M, no L). But about 20 PRs build machinery that F15–F18 drop, and the self-administration work is missing. | v2 has 45 PRs. It drops the machinery of F15–F18: v1's P0-3, P1-2, P1-7, P1-8, P3-2, P3-11, P4-8, P5-1…P5-4 and P7-3. It adds R0-3, the R3-4 game-scoring PR and the five self-administration PRs of phase R4. The v1→v2 mapping is in [plan v2 §5](./2026-12-01-multi-tenant-rbac-implementation-plan.md#5-traceability-r1r73--pr). |

### 2.4 Contradictions between the three documents

| # | Where | Contradiction | Fix |
|---|---|---|---|
| X1 | R43 vs D7 (plan v1 C2) | "Zero disagreements" cannot happen when the mapping narrows access on purpose | Gate on zero *widening* disagreements plus a reviewed narrowing list (v1 already proposes this; apply it to R43) |
| X2 | R15 vs R48 / §5.6 | R15 says "`SYSTEM_ADMIN` bypasses membership", §5.6 says it "acts as `LEAGUE_ADMIN`", and the business design says it "cannot see all leagues without switching on a mode" | One rule (F7): it may enter any league as an admin, its writes are audited, and "all leagues" is an explicit route |
| X3 | §7.1 vs R49 / R53 | Cross-tenant write is "403 (object) or 404 (detail)" | One rule: an object the actor cannot *see* → 404; visible but not permitted → 403 |
| X4 | R46 vs D7 vs v1 C10 | R46 says "`is_staff` MAY be removed entirely", D7 v1 says it is set from roles, and admin needs it | `is_staff` ⇔ `SYSTEM_ADMIN` (F5) |
| X5 | Requirements §6 vs plan v1 | `/api/me/permissions/` and the export are in P5 in the requirements, and in P1/P3 in the plan | Requirements §6 points to the plan; the v2 placement is R1-6 and R7-3 |
| X6 | R12 | It lists `Team`, `Person` as "nullable tenant keys", but they have none | "Global tables carry no tenant key" |
| X7 | R13 (v1 C3) | Knox token claim and subdomain sources do not exist | Use URL kwarg, header (token auth) and session only |
| X8 | D4 vs R54 (v1 C5) | A per-tenant loop scales queries with the number of leagues | Public aggregations are ordinary published-row queries (F15); no loop |
| X9 | Business design vs matrix | The business design says the referee sees "names of the crew they work with", but the matrix row is "read official names unmasked: `o`" without saying whose | Object scope = officials on the same gameday as the acting official |
| X10 | Business design "Effort" | "55 small steps" | Update to the v2 count when the business design is next touched |
| X11 | `AGENTS.md` vs code | `AGENTS.md` calls `GameProgressPageView` "authentication-required", but it has no login mixin (`journey/progress_view.py:4`) | Fix `AGENTS.md` in R0-1; D3 keeps the page public |

### 2.5 Requirements that cannot be tested as written

| R | Problem | Rewrite |
|---|---|---|
| R11 | "Scripted `EXPLAIN` review" has no pass criterion | The `EXPLAIN` of the five busiest visibility querysets shows an index on the leading column, recorded in the PR |
| R30, R32 | "ADR review" | Fine as a process gate. Mark it as such, not as a test |
| R33 | `rg permission_required returns only admin/project uses` | A test listing the allowed call sites |
| R43 | "One full gameday weekend" has no traffic floor | ≥ 1 weekend with ≥ N authorization decisions per app and 0 widening |
| R51 | "before tenancy ships" | Before the first league leaves the platform; independent of the flags (F18) |
| R56 | "Current baseline" is not defined | The k6 run on `8d1e28b1a`, stored with the PR as the baseline |
| R60 | "Once per tenant and cache" | Cache keyed by `(user, league)`, invalidated on switch and on `/api/me/permissions` ETag change |

## 3. Decisions to settle

> **Settled (2026-12-06/07):** see the summary at the top and [§6](#6-decided-in-the-decision-session). The table below is the review's original recommendation.

The [v2 plan](./2026-12-01-multi-tenant-rbac-implementation-plan.md#1-decisions) has the full
reasoning. In order of need:

| D | Question | Recommendation | Needed before |
|---|---|---|---|
| **D15** (new) | Close the open write endpoints before RBAC? | Yes for `POST /api/gamedays/` (R0-3, after a prod data check that no non-staff account created one). Game writes wait for R3-4. | R0-3 |
| **D11** (new) | Store `REFEREE`/`PLAYER` as rows? | No. Derive them from the Moodle session / `Official.user` and `Person.user`. | R1-2 |
| **D12** (new) | Default-scoped tenant managers plus enforcement middleware, or visibility querysets? | Visibility querysets; no raising default managers, no SQL inspection. | R1-3 |
| **D14** (new) | Do league admins get the Django admin? | No. `is_staff` ⇔ `SYSTEM_ADMIN`; a separate league admin site. May a league admin appoint co-admins of their own league? Recommended: yes, audited, with the last admin protected. | R1-2 / R4-1 |
| D7 | Role seed | As in v1: a reviewed CSV per league, kept out of git. But `is_staff` is not derived from roles before R7 (F21). | R2-4 |
| D8 | `SeasonLeagueTeam` uniqueness | As in v1: report → merge → constraint. | R2-1 |
| **D10** (new) | What is the current season of a league? | The newest season with an SLT row for that league; the league admin can override it. | R1-4 |
| D2 | Team scope | Derived from `SeasonLeagueTeam`; no `home_league`. | R1-4 |
| **D13** (new) | `offd` / officials department | A narrow platform role `OFFICIALS_COORDINATOR` that holds only `officials.manage`; needs an ADR (R32). | R3-6 |
| D3 | Public reads | Everything public today stays public. No manifest is needed once D12 is taken: public routes simply read published rows. | R5-1 |
| D5 | God mode | Audit `SYSTEM_ADMIN` writes in a league; "all leagues" is an explicit route; no header. | R3-2 |
| D4 | Cross-league | Published aggregations are public queries. Bridges (eligibility, transfers) are authorization inputs, not read scopes. | R3-5 |
| D9 | DB platform | Stay on MariaDB (no change). | — |

## 4. Code drift since `a34514c7a`

Plan v1's C1–C13 were measured on `a34514c7a`, and master has moved 198 commits since. The
full table is in [plan v2 §6](./2026-12-01-multi-tenant-rbac-implementation-plan.md#6-code-drift-on-8d1e28b1a).
The changes that alter the plan are:

- `StaffOnlyMixin` moved to `gamedays/season_rollover_views.py:33` and has **6** subclasses, not 7.
  The gameday HTML views carry their own `test_func`s (`gamedays/views.py:335, 394, 639, 721, 734`).
- `gamedays/api/` is split into `gameday_views`, `result_views`, `game_views` and
  `game_device_views`. `_check_gameday_mutation_permission` (`gameday_views.py:73`) is the single
  choke point for publish, auto-assign and result writes. `write_guards.py` has no user check.
- `officials/selfservice` is now a package. Its write predicates sit in one module
  (`officials/selfservice/policy.py`: `can_edit_official`, `SelfServiceWriteMixin`,
  `can_take_over_typed_name`, `can_reclaim_official`), moved there verbatim for RBAC to fold in.
- Remediation is done. Phases 0–7, 3b (#2729) and 8 (#2730) are merged and closed, so nothing
  in flight competes for the seams. New gates every RBAC PR must pass: OpenAPI schema freshness
  plus generated `ls-client` types (new endpoints regenerate both), source size budget, radon
  grade E, props budget, frontend boundaries, the diff-scoped query-assertion gate and the
  event-literal check.
- Counts (re-measured 2026-12-07 on `2e67a21d2`): `is_staff` **173** occurrences in **45** files,
  **144** matching lines in **43** files, **21** template sites in **12** templates, **7**
  frontend `useIsStaff` uses. The first pass quoted 168/42; that number reproduces on no ref and
  is dropped. Also **58** concrete
  models, **15** commands, **50** admin registration sites and **2** raw-SQL sites outside migrations.

## 5. Open questions

The running list of what is still open, updated after every decision taken with Chris in the
decision session on 2026-12-05. A decided item moves to [§6](#6-decided-in-the-decision-session)
and into the requirements' [decision section](./2026-11-27-multi-tenant-rbac-requirements-and-plan.md#4-decisions--settled-defaults-and-open-questions).

| Q | Topic | Source | Blocks | Status |
|---|---|---|---|---|
| Q19 | D25–D27 need the league admins' confirmation (player logins, cross-league transfers, youth leagues); Chris agrees with all three | business design | R3-5 | agreed by Chris; ask the league admins before R3-5 |
| Q20 | Chris's veto on the technical suggestions D2–D5, D9, D23, D24 (none changes user behaviour) | decision session | R0 exit | suggested; open until Chris confirms or overrules |
| Q26 | Turn the `people` area on early for one volunteer league (PR review, plan §2.1); does not reopen D33 | PR #2799 review | R4 | suggested; awaiting Chris |
| Q27 | Close the roster **read** now too? `PasscheckRosterAPIView.get` returns any team's unmasked roster to any login on the gameday's date (`passcheck/api/views.py:87`); R0-5 closes only the PUT | independent re-review | R0-5 | recorded as a known gap until R3-5/R5-2; awaiting Chris (closing it now may affect who reads rosters at the field today) |

## 6. Decided in the decision session

Each decision is recorded with its rationale in the requirements'
[decision log](./2026-11-27-multi-tenant-rbac-requirements-and-plan.md#decision-log) and applied to
the requirements, the business design and plan v2.

| Q | Decision | Date |
|---|---|---|
| Q18 | **Equivalence stage exists** (Chris, 2026-12-07); it runs on a different machine than the agent sessions, so Chris runs the equivalence checks there | 2026-12-07 |
| Q1 | **D11:** store only `SYSTEM_ADMIN`, `LEAGUE_ADMIN`, `TEAM_MANAGER`; `REFEREE` and `PLAYER` are derived | 2026-12-06 |
| Q2 | **D16:** the kernel takes `Actor(user, official_id)`; referees keep the Moodle sign-in | 2026-12-06 |
| Q3 | **D12:** `visible_to(actor)` querysets on non-public sets; R16, R24 and R21's SQL half dropped; 404 invisible / 403 visible | 2026-12-06 |
| Q4 | **D14:** no Django admin for league admins; `is_staff` ⇔ `SYSTEM_ADMIN`; a separate `/league-admin/` site | 2026-12-06 |
| Q5 | **D18:** `game.score` for the officiating team's TMs and `SCOREKEEPER`s, officials signed up for the gameday (D30) and the game's LA; `SCOREKEEPER` is a team-scoped preset (R65) | 2026-12-06 |
| Q6 | **D17:** grants are presets or single actions with a scope; one delegation rule (grant only what you hold, in your scope, never to yourself; last `people.manage` holder protected) replaces a grant table (R66, R67) | 2026-12-06 |
| Q7 | **D19:** `can()` matches each grant's scope against the object; grants loaded once per request | 2026-12-06 |
| Q8 | **D15:** gate `POST /api/gamedays/` now (R0-3); game writes wait for R3-4. **Changed 2026-12-07:** staff and existing gameday authors may still create until the `gamedays` area is *on*; no prod data check needed | 2026-12-06, 2026-12-07 |
| Q9 | **D10:** current season = newest season with an SLT row for the league; LA override in `LeagueSeasonConfig`, forward only (confirmed 2026-12-07) | 2026-12-06 |
| Q10 | **D13:** `OFFICIALS_COORDINATOR` platform preset holding `officials.manage`; granted by `SYSTEM_ADMIN` only | 2026-12-06 |
| Q11 | **D7:** reviewed CSV per league; no automatic `SYSTEM_ADMIN`; `is_staff` untouched until R7-2 | 2026-12-06 |
| Q12 | **D8:** report → merge → `UniqueConstraint(season, league)` | 2026-12-06 |

**Confirmed by Chris on 2026-12-07** (the round on everything that changes user behaviour):

| Q | Decision | Date |
|---|---|---|
| Q14 | **D20–D22:** invitation links; team accounts deactivated per league, between seasons; the `/league-admin/` registrations | 2026-12-07 |
| Q17 | **D25–D27:** no player logins yet; transfers per side; youth leagues separate. Chris agrees; the league admins still confirm (Q19) | 2026-12-07 |
| Q21 | **D28, D29:** interim roster-PUT gate; drafts hidden on every gameday read route now | 2026-12-07 |
| Q22 | **D30 (changed):** referee rights from the gameday signup, on every game of that gameday; `game.assign_officials` gives no rights; R2-7 dropped | 2026-12-07 |
| Q23 | **D31, D32:** cross-league guards; a team's current league is its newest-season SLT league | 2026-12-07 |
| Q24 | **D33 (changed):** no pilot; one silent test weekend for all leagues, then everything *on* in one switch; team accounts per league between seasons | 2026-12-07 |
| Q25 | **D34 details:** 14-day expiry, one open request per right; Django admin only for `SYSTEM_ADMIN` grant holders (R4-6) | 2026-12-07 |

**Still suggested** (technical, not confirmed; see the summary at the top):

| Q | Suggestion | Date |
|---|---|---|
| Q13 | **D2, D3, D4, D5, D9** as in the summary | 2026-12-07 |
| Q15 | **D23:** deferrals; R22 limited to `export_league` | 2026-12-07 |
| Q16 | **D24:** denial sampling and retention | 2026-12-07 |

## 7. Second review (2026-12-07)

An independent read-only review checked the four documents against master `c52db7b42` (61 commits
past `8d1e28b1a`). Its findings and what was changed:

| # | Sev | Finding | Fix applied |
|---|---|---|---|
| 1 | H | R0-3/D15 gated an unrouted class; `POST /api/gamedays/` is `GamedayViewSet.create` (login only) | R0-3 retargeted; dead class deleted; tests through the URL; D15 corrected |
| 2 | H | Open writes missing: `PasscheckRosterAPIView.put` (any account rewrites any roster), `GameScoreAPIView.put`, gamelog delete | R0-5 (D28); R65, R3-4 and C14 extended |
| 3 | H | A league admin could pull another league's team into SLT, or roll the current season back, and so gain rights over it | D31 guards in R3-3/R4-3; D10 override forward-only |
| 4 | H | Referee rights unscoped; one self-signup would give `game.score` on every game of a gameday | D30: per-game `GameOfficial` set by LA/officiating team; matrix cells `o (assigned)`; `assigned_by` in R3-4 |
| 5 | H | Invitations could set the password of an existing (even staff) account | D20/R4-2: existing accounts link only after logging in as them; R66 re-checked on accept |
| 6 | H | R4-4 retired team accounts while username-as-identity code and field scoring still needed them | R4-4 waits for R3-4, R3-5, R3-9 in that league; critical path updated |
| 7 | M | Hidden R1 dependencies; no context middleware; no way for lower layers to filter by grants | Catalogue into R1-2; R1-4 before R1-3; Official.user paths in R2-2; new R1-7 middleware (R13, R14); `scopes_for` on the port |
| 8 | M | Shadow stage blind to game writes; R43 floor unreachable for small apps | Shadow hook on the game write path in R2-5; per-app floor in R43 |
| 9 | M | Drafts are public through the gameday API today | D29, in R0-3; R5-1 narrows it later |
| 10 | M | League staff keep global power until R7-2; `is_superuser` bypasses not inventoried; teammanager writes have no R3 PR | Risk recorded in §8 of the plan and the R4 exit; `is_superuser` in R7-2's inventory; teammanager views in R3-5 |
| 11 | M | Master drift: chat-agent models (62 models), 16 commands, `data_access.py` repeats the username and draft rules | R0-4 walks nested `models.py`; `data_access.py` in R2-5, R3-9, R5-1; counts in C12 |
| 12 | M | `GrantAdmin` would bypass `grant()`/`revoke()` | Read-only admin; deletes refused outside `revoke()` |
| 13 | M | No field for the season override; `LeagueRuleset` shared across leagues; `eligible_in` reaches other leagues | `is_current` and `LeagueRuleset.league` migrations in R4-3; copy-on-edit; D31 |
| 14 | M | Transfers: matrix said both teams, D26 says per side | Matrix, business design and R3-5 aligned to D26 |
| 15 | M | `Official.user` could not be matched from `external_id`; identity fallback unflagged; remember-me path ignored | Link on Moodle sign-in while logged in (R2-2); fallback behind a flag; R1-7 uses `restore_moodle_session` |
| 16 | L | R0-2: line 59 only sets a template flag | Test asserts the flag; `deleteuser` GET-delete fixed in R3-5 |
| 17 | L | Offline 403 is already terminal (`conflict.ts:156-170`) | R3-4 pins the kernel's 403 detail so it never looks like a session expiry |
| 18 | L | Matrices lacked the new presets and some actions | `SCOREKEEPER` and `OFFICIALS_COORDINATOR` columns; rows for lock release, `people.manage`, `officials.manage` |
| 19 | L | Stale text (requirements status, §5.1, R42, §3.1.2), R58/R48 without PR, CI runs MySQL, `actor.py` location | Banners and rewrites; R58 → R3-4; R48 → R3-2 plus the main admin (D5); MySQL noted in R1-2; `actor.py` in `core/authz` |
| 20 | L | No PR captures the k6 baseline | R0-6 |

The plan grew from 45 to 48 PRs (R0-5, R0-6, R1-7). The fixes were substantial, so a second
review pass checked them.

**Second pass.** It confirmed the code references, the PR counts, R4-4's gating, R0-5, R1-2's
locked admin, R1-7, the invitation password rule, the transfer row and the traceability (every
R-id mapped, dropped or deferred). It found:

| # | Sev | Finding | Fix applied |
|---|---|---|---|
| H1 | H | `GameOfficial.assigned_by` could be written by the client or inherited through self-adds, claims and the import | D30 amended: server-set, read-only, cleared on changes by writers without `game.assign_officials`; writers listed in the new R2-7. *Superseded by D30 as changed by Chris (2026-12-07): rights come from the gameday signup, `GameOfficial` gives none, so `assigned_by` and R2-7 are dropped; the officials write is gated as `game.assign_officials` in R3-4* |
| H2 | H | Assigning officials was inside `game.score`, so a scorekeeper or TM could hand out pass-check rights they do not hold | New action `game.assign_officials` (LA, officiating TM); an assignment carries only the assigner's rights; both matrices |
| H3 | H | Deleting SLT rows still rolled the season back; a team could be pulled in between seasons | D32: a team's current league is its newest-season SLT league; deleting current/past SLT rows is `SYSTEM_ADMIN` only (D31) |
| M1 | M | Plan §1 D15 still named the unrouted class | Rewritten |
| M2 | M | Drafts also leak through `GamedayRetrieveUpdate`, `GamedayScheduleView`, games and list routes | D29 and R0-3 cover every gameday read route |
| M3 | M | Provenance arrived after the shadow and R1-3 tests needed it | Moved into R2-7, before R2-5. *Superseded: R2-7 dropped with the D30 change; R1-3 tests signups instead* |
| M4 | M | A conditional unique constraint is ignored on MySQL/MariaDB | `current_for_league` nullable column with a plain unique constraint |
| M5 | M | Middleware restoring the remember-me cookie would rotate it and log referees out | R1-7 reads the session only; restoration stays in the existing views |
| M6 | M | D5 vs R48 vs business design disagreed on the "all leagues" route | All aligned: the main Django admin, no extra route |
| M7, M8 | M | R37 still named signups; predicates per gameday | R37 changed (D30); predicates take a game |
| L1–L8 | L | §1 lacked D28–D31; stale counts and baselines; missing columns; invitation acceptor; ordering of R1-6/R1-7; D28's limits; superseded clauses kept | All applied; D28's limits recorded as accepted; R42/R43 old clauses struck |

The plan now has **49 PRs** (R2-7 added). The second-pass fixes are narrower than the first
round's; they were checked by re-reading the affected rows, not by a third review.

## 8. PR review (2026-12-07)

The PR #2799 review (2026-12-07) checked the docs against `origin/master` `256b1dffe`. The claims were re-checked on `2e67a21d2`.
Every finding is applied to plan v2 and the requirements:

| # | Sev | Finding | Fix applied |
|---|---|---|---|
| H1 | H | The gameday list ETag hashes no actor; with actor-dependent drafts one URL has two bodies under one ETag | R0-3 and R5-1: actor scope in the ETag input, `Cache-Control: private` + `Vary`; tests for author ≠ anonymous ETag |
| H2 | H | `LeagueRollout(league NULL, area)` repeats the MariaDB NULL-uniqueness hole; missing rows undefined | R1-8: derived `scope_key`, `UniqueConstraint(scope_key, area)`, data migration seeds all rows, a new league is seeded *off*, missing row = *off*; R68 updated |
| H3 | H | `decide()` takes the legacy result, so the old check runs in *on* | `legacy` is a thunk, called zero times in *on* (D33 row, R1-8, R68) |
| H4 | H | The shadow gate passes with zero decisions | R43 and §2.1: minimum decisions per area; below it the area is *not exercised*, never green |
| H5 | H | Invitations have no delivery or recovery, and D21 depends on them | R4-2: pending list with copy and regenerate; mail backend a named prerequisite before team accounts retire (risk row) |
| H6 | H | `SCOREKEEPER` assumes the volunteer has an account | R4-4 gate: every officiating team has an accepted scorer; match-day fallback named (LA scores, or reactivate one team account) |
| M | M | D15/R0-3 described the viewset as `AllowAny` | Restated: reads `AllowAny` including drafts, `create` effectively login-only (this was already so on `c52db7b42`; the description was imprecise, not drifted) |
| M | M | Draft detail must 404, not just be filtered | R5-1: `visible_to` on the object lookup; draft pk → 404 on every detail route |
| M | M | k6 baseline captured after R0 changes behaviour | R0-6 lands first on the pre-R0 commit, hash recorded |
| M | M | "Every PR zero diffs" contradicts R0; zero diffs not measured | R0 exception stated; R0-6 records golden public responses, diffed after every R1–R6 PR |
| M | M | Three switch mechanisms | `AUTHZ_SHADOW` dropped (shadow is a rollout mode); `AUTHZ_CONTEXT` and `AUTHZ_OFFICIAL_LINK` name their removal PR (R7-2) |
| M | M | Audit writes on the scoring path not budgeted | The actor is already stored on the written row (`GameEvent.author`, `TeamLog.author`, set by every writer), so no extra column and no extra insert; covered by query counts and the k6 comparison |
| M | M | Stale ranges, a duplicated phrase, dangling R2-7 references, stale `is_staff` counts | Fixed; C6 re-measured on `2e67a21d2`; R0 entry re-measures C1–C22 after the rebase |
| L | L | R7-1's rollback needs a restore | R7-1 removes code only; tables dropped one release later in R7-5 |
| L | L | `Gameday.author` defaults to pk 1 | R0-3 test; default moves to a system user or user 1 is excluded |
| L | L | `access/` will grow past the size budget | R1-2 fixes the module layout |
| L | L | Two copies of the scorecard 403 pattern | One shared detail in `core/authz/errors.py` (R1-1) with one test |
| S | — | Turn `people` on early for one volunteer league | Added to §2.1 as optional, awaiting Chris (Q26) |

Still 52 PRs: the golden test joins R0-6, and the table drop joins R7-5.

**Follow-up pass (same review).** Re-checking the applied fixes found five residuals, all now
applied:

| # | Finding | Fix applied |
|---|---|---|
| 1 | R3-4 added a `recorded_by` column the code already has | R3-4 drops that migration: `GameEvent.author` and `TeamLog.author` are the actor and every writer sets them, so a test asserts the column instead. *Second pass:* the `default=1` note was the wrong mechanism — `TeamLog.author` is `SET_DEFAULT`, so deleting a user rewrites their rows to user 1; R3-4 makes it nullable with `SET_NULL`, like `GameEvent.author` |
| 2 | R1-8's "copy the platform state" cannot work for the eight league areas (platform rows exist only for `admin`, `officials-dept`, `misc`) | R1-8: a new league is seeded *off* for its eight league areas |
| 3 | C6's number did not reproduce (three counts circulated) | C6 states the exact `git grep` command and its result on `2e67a21d2`: 144 matching lines / 43 files (173 occurrences / 45 files under the requirements' `rg -o` metric); the requirements' §2 protocol now carries the same re-measure. *Corrected after the second pass: the first fix said 146/44 because its filter missed the root-level `tests/` directory* |
| 4 | R7 spans two releases but read as one phase | §2's R7 exit says the phase closes after R7-5, in the release after R7-1 |
| 5 | R0-6's golden test carved out one endpoint permanently | R0-6 re-records at the end of R0; R1–R6 diff against the post-R0 recording, so later drift there is visible |

A third read found one imprecision: C14 said the game writes have *no* permission class, but
`GameScoreAPIView.put`, the device lock and the summary/roster reads carry a bare
`IsAuthenticated` (the rest fall back to DRF's `IsAuthenticatedOrReadOnly`). Authentication alone
is still the whole gate, which is C14's point; the sentence now says that instead.

C11's open item ("agent stage status to confirm") is closed: the stage exists on `servyy-test.lxd`
as the `ls_agent_stage` ref/cand pair and is reachable on request from the laptop, so an agent
session asks a laptop agent to run the equivalence checks (Chris, 2026-12-07).

The business design also gained the open Q26 (early `people` slice) and no longer implies it is
decided.

## 9. Independent re-review (2026-12-08)

A separate agent re-read the four documents at `32400bf79` against master `2e67a21d2`, without the
earlier reasoning. The key code claims were re-checked by hand before applying:

| # | Sev | Finding | Fix applied |
|---|---|---|---|
| 1 | H | DRF authenticates Knox tokens inside the view, so a middleware-built actor is anonymous for every SPA call | R1-7: the actor is rebuilt in `APIView.initial()` after authentication; token-auth test |
| 2 | H | A Moodle-only referee is anonymous to Django: game writes refuse them before `decide()`, `author` cannot hold an official, and session-only writes would lose CSRF | R1-7 `OfficialSessionAuthentication` with CSRF; R3-4 `CanPermission` admits official actors; `GameEvent`/`TeamLog` get an `official` FK; their writes are declared, intended widenings in the shadow gate |
| 3 | H | The scorecard writes the crew on "Spiel starten" (`useGameStart.ts`, `result_views.py:36-41`); a 403 there aborts every game start for scorekeepers and referees | The crew write is allowed for `game.assign_officials` **or** `game.score` on that game (today's behaviour; a crew row gives no rights under D30); matrix and business design updated |
| 4 | H | The rollback lever lives in the admin that needs a `SYSTEM_ADMIN` grant nobody seeds | R2-4 seeds named `SYSTEM_ADMIN`s; R4-6 refuses to go *on* with fewer than two; R1-8 adds `set_rollout` as a server-side break-glass |
| 5 | M | Drafts' games still leak through per-game routes and the HTML list/detail | R0-3 covers them through one `hide_drafts` helper (now size M); D29 updated |
| 6 | M | The `/games/` ETag has no actor either | R0-3 and R5-1 treat `generate_gameday_games_etag` too |
| 7 | M | Roster GET returns any team's unmasked roster to any login | Recorded as a known gap; open question Q27 |
| 8 | M | Rolling back `rosters`/`scoring`/`misc` after team accounts retire locks TMs out | R1-8 refuses it while `team-accounts` is *on*; §2.1 rollback rule |
| 9 | M | A shared team account could be linked to an official | R2-2 refuses team accounts |
| 10 | M | R0-4 would miss the `access/models/` package | R0-4 walks `models/` packages too |
| 11 | M | §7 put R3 after the shadow weekend and skipped R5/R6 on the critical path | §7 corrected |
| 12 | M | Shadow undefined for queryset filters and new actions; R43 per app vs §2.1 per area; step 1 invited while all *off* | §2.1 defines shadow per area; R43 per area; step 1 seeds only, invitations from go-live (or Q26) |
| L | L | R7 entry demanded `team-accounts` *on*; `deleteuser` POST-only undeclared; author-default migration; SLT under two areas; stale §4/§5 text; P2-4 mapped twice; business design rows misaligned and question 1 stale | All fixed |

Checked and sound by the re-review: every code citation on `2e67a21d2`, PR counts (52), §5 coverage of R1–R70, `Gameday.author` read-only in the serializer, the
D31/D32 guards and R1-8's uniqueness rules. C6's number was **not** sound: the re-review read
146 / 44, which its filter produced by missing the root-level `tests/` directory; the correct
count is 144 matching lines / 43 files (173 occurrences / 45 files, templates 21 / 12), and C6 now carries it.
Still 52 PRs.

## 10. Regression check (2026-12-08)

Four read-only audits compared every function that works on `2e67a21d2` with the plan: the
[regression check](./2026-12-08-multi-tenant-rbac-regression-check.md). Seven functions would have
been lost without a decision. The biggest is the match-day pass check, which the officiating team's
account runs today. Chris decided all of them to keep today's behaviour (D35–D42, new R71–R73).
About 30 further gaps were closed in the PR rows without a decision. Still 52 PRs.

**§5 of that doc was reviewed against the code and folded into plan §2.2.** Three of its five
data checks could not be answered as written: nothing records who ran the officials import, license
check, Moodle report or matchreport (no actor on any row, no username in access logs); "active
teams" was undefined because `Team` has no `is_active`; and "association accounts" was undefined
although the code has a precise test (`username == Association.abbr`, `officials/views.py:719`).
Four checks the new decisions need were missing: team accounts (D42), template owners and sharing
(D39), dbaccess approvers (D20), and who creates teams today (D40 — **not collectable**, `Team` has
no `created_by`). §2.2 now carries B1–B8 and D1–D4 with the queries; the regression check's §5
points there.

## 11. Go-live log

One row per pre-check run ([plan §2.2](./2026-12-01-multi-tenant-rbac-implementation-plan.md#22-pre-checks)).
Counts only; the named lists stay with the league reviews.

| Date | Check | Result | Run by | Note |
|---|---|---|---|---|
| — | — | not run yet | — | — |

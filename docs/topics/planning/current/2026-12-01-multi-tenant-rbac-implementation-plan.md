# Multi-tenant RBAC — implementation plan

| | |
|---|---|
| **Status** | Proposal — awaiting decisions D7, D2, D3 (see §1) |
| **Date** | 2026-12-01 |
| **Grounded in** | `origin/master` `a34514c7a` (release 6.4.0); PR states read on 2026-12-01 |
| **Implements** | [Fresh multi-tenant RBAC — requirements and implementation plan](./2026-11-27-multi-tenant-rbac-requirements-and-plan.md) (R1–R64, D1–D9, P0–P7) |
| **Companion** | [Business design](./2026-12-01-multi-tenant-rbac-business-design.md) — the same plan for league admins and non-developers |
| **Tracking** | [#2594](https://github.com/dachrisch/leaguesphere/issues/2594) |

This document turns the requirements into a stack of **55 small PRs**. Every PR either sits behind a
feature flag or stays inert until one flips, keeps the equivalence report clean, and is merged by a
human. The agent never merges. The code has moved since the requirements were written; the drift
is listed in [§6](#6-code-drift-conflicts-and-gaps). It changes one architecture rule: the tenancy
primitives belong in `core`, not in `access`.

**Three decisions to make first**

1. **D7** (before P2): map today's staff to roles from a reviewed CSV. Keep `is_staff` only as the Django-admin gate, set from the roles.
2. **D2** (before P3): team scope is derived from `SeasonLeagueTeam`. No `Team.home_league` for now.
3. **D3** (before P1-6): public reads stay global and are declared in a route manifest, each calling `unscoped(reason=…)`.

**Suggested first PR:** P1-1 `feat(core): tenant context on contextvars`. It adds
`core/tenancy/context.py` with no wiring, so it causes zero behaviour change and zero equivalence
diffs. It also settles the layering question against `.importlinter` (C1) before anything depends
on it. P0-2 (tenancy coverage check) can run in parallel; it needs no decisions.

---

## 1. Recommendation per open decision

D1, D6 and the library half of D9 are settled and not repeated here. Each decision below says when
it is needed, which may be earlier than gate 0b in the requirements.

### D7 — Migrating `is_staff` · needed before P2

- **Pick:** classify the sites into four classes and migrate app by app. Seed roles from a
  **reviewed mapping CSV**. Keep `is_staff` only as the Django-admin gate, set from the roles
  (LEAGUE_ADMIN or SYSTEM_ADMIN ⇒ `is_staff`).
- **Why:** a mechanical `is_staff → SYSTEM_ADMIN` grants too much and makes the shadow-read gate
  meaningless. Django admin needs `is_staff=True` to log in, so the R46 option "remove entirely"
  would need a custom `AdminSite`. The mapping proposal can be generated from data:
  `Gameday.author` per league for staff, `Team.name == username` team accounts
  (`gamedays/service/team_permission.py:22`), the `UserPermissions` "Teammanager" rows, and the
  `offd` account (`officials/views.py:587,603`).
- **Cost:** one CSV review, about one person per league. Shadow-read then reports *narrowing*
  disagreements (intended by the mapping) separately from *widening* ones (blockers). R43 has to be
  reworded (§8). `offd` needs its own decision: LEAGUE_ADMIN in all 13 leagues, or REFEREE plus an
  unmask grant. The CSV contains personal data and stays out of git.
- **Blocks:** R35, R41–R46, P2-5, P2-6, P2-8, all of P4.

### D2 — Team scope · needed before P3

- **Pick:** derived membership. A team is visible in a league if `SeasonLeagueTeam` lists it for
  that league and season. No `Team.league` FK, and no `home_league` yet.
- **Why:** `Team` has no league FK (`gamedays/models.py:67-82`) and changes league between seasons.
  A `home_league` hint would be mistaken for the isolation key the first time someone filters on
  it. R6 stays a documented option that the team-admin UX can request later.
- **Cost:** team reads join the M2M through table, which needs a composite index (P3-3). Creating a
  team as LEAGUE_ADMIN has to add it to the current season's `SeasonLeagueTeam` in the same
  transaction, or the new team is invisible: one service function plus tests in P3-6. Depends on D8.
- **Blocks:** R5, R6, R36, P3-6, passcheck/teammanager isolation.

### D3 — Public reads · needed before P1-6

- **Pick:** snapshot, sitemaps, `/share/widget/`, the liveticker read and SSE routes, and the
  game-progress page with its feed stay global. Each is a manifest entry with a stated reason and an
  `unscoped(reason=…)` call site.
- **Why:** these routes are anonymous today. The journey feed uses `IsAuthenticatedOrReadOnly`
  (`journey/api/progress_views.py:26`) and `GameProgressPageView` has no login mixin. The snapshot is
  already the declared public API (`gamedays/api/urls.py:94`). Scoping these routes would break
  embeds and SEO without improving isolation.
- **Cost:** about 10 manifest entries, each with a test that proves the route is anonymous and
  global. The open chat-agent PRs (#2646–#2654) add `league_manager/chat_agent` routes, which must
  declare their tenant behaviour too.
- **Blocks:** R16, R21, R29, P1-6, P3-4.

### D4 — Cross-league reads · before P3-7

- **Pick:** the two explicit mechanisms from the requirements (an `is_global` aggregation route,
  plus bridge tables), with one change: an aggregation is a single `unscoped(reason)` query over an
  explicit `league__in=` set, **not** a `tenant_scope()` loop.
- **Why:** a loop over 13 leagues runs 13× the queries and breaks R54's constant query count.
- **Cost:** each aggregation (league points in `league_table/models.py`, `EligibilityRule.eligible_in`
  `passcheck/models.py:122-131`, `TeamRelationship` `:107-119`, journey dashboard) gets a manifest
  entry and a test that it returns published rows only.
- **Blocks:** R10, P3-7, P3-8, P5-1.

### D5 — God mode and audit depth · before P4-7

- **Pick:** no silent bypass. A per-request opt-in through an `X-LeagueSphere-God-Mode: <reason>`
  header or a session toggle with a banner. Audit writes, denials and god-mode use, never reads.
- **Why:** with a silent superuser bypass the isolation suite proves nothing in production, and one
  leaked admin session exposes every league. Auditing reads adds a write per request on gameday
  weekends.
- **Cost:** one `AuditEvent` table and a banner. Cross-league admin work needs a toggle. The P1-4
  kernel needs no change: god mode lives in the context layer.
- **Blocks:** R47, R48, P4-7, P4-8.

### D8 — `SeasonLeagueTeam` uniqueness · before P2-1

- **Pick:** run `report_duplicate_season_league_teams` on a prod clone now. Merge duplicates in a
  data migration (union of their teams into the lowest pk), then add
  `UniqueConstraint(season, league)`.
- **Why:** the model has no constraint (`gamedays/models.py:85-91`), and both TEAM_MANAGER scope and
  D2 read this table. The report command already exists
  (`gamedays/management/commands/report_duplicate_season_league_teams.py`).
- **Cost:** one S-sized PR. Rolling back drops the constraint but does not split merged rows; the PR
  documents that.
- **Blocks:** R4, R36, D2.

### D9 — Database platform · confirm, no work

- **Pick:** stay on MariaDB. Enforce isolation in the application layer, with constraints and
  indexes as defence in depth.
- **Why:** backups, `dbaccess` (per-request MySQL accounts since #2598), the LXC test DB and every
  migration are MariaDB. Without RLS, the enforcement middleware (R21) and `execute_wrapper` are the
  safety net, so P1-8 is not optional.
- **Cost:** none now. Check the production MariaDB version for `CHECK` support (10.2+) before P1-3.

---

## 2. Stack diagram

One `gh stack` per phase; in P3 and P4 one stack per app, so apps move independently.

```mermaid
flowchart LR
  X["#2674 / green master ✓"] --> P0
  G0a{{"gate 0a ✓"}} --> P1
  P0["P0 · 3 PRs<br/>decisions, coverage check,<br/>raw-SQL inventory"] --> P1
  D3{{"D3"}} -.-> P1
  P1["P1 · 9 PRs<br/>core/tenancy, UserRole, kernel,<br/>middleware, /api/me — flags off"] --> P2
  D78{{"D7 + D8"}} --> P2
  P2["P2 · 8 PRs<br/>identity links, role seed,<br/>dual-write, shadow-read"] --> SOAK{{"shadow weekend:<br/>0 widening"}}
  SOAK --> P3
  G0b{{"gate 0b: D2, D3, D4"}} --> P3
  P3["P3 · 12 PRs<br/>read isolation per app,<br/>export before prod flip"] --> P4
  D5{{"D5"}} --> P4
  P4["P4 · 9 PRs<br/>writes through can(),<br/>god mode, admin isolation"] --> P5
  P5["P5 · 4 PRs<br/>nested routes, envelope,<br/>throttles"] --> P6
  P6["P6 · 5 PRs<br/>ls-client permissions,<br/>switcher, menus, outbox"] --> P7
  P7["P7 · 5 PRs<br/>remove legacy, security<br/>audit, k6 load test"]
```

---

## 3. Delivery plan per phase

Sizes: **S** < 300 changed lines, **M** 300–700; **L** is avoided by splitting. Every PR also carries
the repo gates from `AGENTS.md`: TDD with a red test first, `assertNumQueries` on every touched
test, `black`, `lint-imports`, `check_app_boundaries.py`, `check_scope_coverage.py`, 100 % branch
coverage of changed functions per shard, and DCO sign-off. The tables do not repeat them.

*Equivalence* means the report from `scripts/equivalence`. With flags off it must show zero diffs.
With a flag on, the diffs must match a committed `scripts/equivalence/intended-rbac-<app>.json`,
the same pattern as `intended-phase2-cutover.json`.

### P0 · Decisions & invariants (3 PRs)

- **Entry:** #2601 merged
- **Exit:** Gate 0b: D2–D5, D7–D9 recorded; coverage check fails on an unlisted model
- **Flag:** `none (tooling + docs)`

| PR | Title | R-ids | Touches | Tests | Gate | Rollback | Size |
|---|---|---|---|---|---|---|---|
| P0-1 | `docs(rbac): record D2–D9 decisions and re-measure the baseline` | — | docs/topics/planning/current/2026-11-27-multi-tenant-rbac-requirements-and-plan.md | docs only; counts from the §2 protocol re-run on master | Chris signs off the decisions; closes gate 0b | revert | S |
| P0-2 | `ci(rbac): tenancy coverage check over all 59 models` | R4, R12 | scripts/check_tenancy_coverage.py, scripts/tenancy_matrix.txt, scripts/tests/test_check_tenancy_coverage.py, .circleci/scope-mapping.txt | fixture trees: unlisted model fails; stale entry fails; nullable tenant key outside the global allowlist fails | runs in the always-on scope_coverage job (stdlib only, like check_app_boundaries.py) | drop the CI step | S |
| P0-3 | `ci(rbac): raw-SQL and unscoped() inventory` | R20, R23, R55 | scripts/check_raw_sql.py + allowlist (db_guard.py:79, reset_demo_database.py:59, gamedays migrations 0028/0029) | a new cursor()/.raw()/RawSQL fails; annotated sites pass; unscoped( count reported per PR | scope_coverage job | drop the CI step | S |

### P1 · Foundation (9 PRs)

- **Entry:** Gate 0a (satisfied)
- **Exit:** Context, kernel, middleware unit-tested; zero behaviour change in stage with flags off; equivalence zero diffs
- **Flag:** `TENANCY_RESOLUTION=off, TENANCY_STRICT (tests only)`

| PR | Title | R-ids | Touches | Tests | Gate | Rollback | Size |
|---|---|---|---|---|---|---|---|
| P1-1 | `feat(core): tenant context on contextvars` | R17, R18 | core/tenancy/__init__.py, core/tenancy/context.py, core/tests/test_tenancy_context.py | set/reset, nested scope restores the previous value, exception path, asgiref sync_to_async copy, reused thread does not leak | lint-imports green (core imports no app); equivalence zero diffs (nothing wired) | revert | S |
| P1-2 | `feat(core): TenantScopedManager, unscoped() and the bypass registry` | R19, R20, R21 | core/tenancy/querysets.py, core/tenancy/registry.py, core/tenancy/checks.py | TenantContextMissing raised (not [] or DoesNotExist); unscoped(reason) logs once; registry records scoped/unscoped; system check fails on a mistyped tenant_field | no model converted, so zero diffs | revert | S |
| P1-3 | `feat(access): UserRole with scope_key constraints and role audit` | R1, R2, R3, R32, R40, R47 | access/{apps,models,managers,admin}.py, access/migrations/0001_initial.py, league_manager/settings/base.py INSTALLED_APPS (after gamedays), .importlinter (access in the top sibling group) | DB rejects duplicate SYSTEM_ADMIN and LEAGUE_ADMIN; every invalid §3.1.2 combination; mismatched scope_key; bulk_create()/update() derive scope_key; RoleAudit row per change | makemigrations --check; reversible migration; zero diffs | migrate access zero | M |
| P1-4 | `feat(access): policy kernel can() and the role matrix` | R33, R34, R35 | access/policy.py, access/actions.py, core/tenancy/policy.py (port + DRF adapter), access/apps.py ready() registration | parametrised 6 roles × 16 actions from §3.4, anonymous published/draft, SYSTEM_ADMIN platform vs in-tenant, unregistered policy fails the system check, role set = 1 cached query | zero diffs (no caller yet) | revert | M |
| P1-5 | `feat(access): team, ownership and assignment predicates` | R8, R36, R37 | gamedays/models.py SeasonLeagueTeam.teams_for(league, season), access/predicates.py | a team that changed leagues gets no rights in the old league; a referee sees assigned gamedays only; author is one input next to the role | zero diffs | revert | S |
| P1-6 | `feat(league_manager): tenant resolution middleware and route manifest` | R13, R14, R15, R16, R24, R28 | league_manager/middleware/tenancy.py, access/routing.py (ROUTE_TENANT_POLICY by URL name), base.py MIDDLEWARE after AuthenticationMiddleware (:89), TENANCY settings | precedence URL > header > session; conflict → 403 + tenant_source_conflict; unknown → 404; no membership → 403 vs public-read 200; no tenant → 400 tenant_required or HTML redirect; unlisted /api/ route rejected; envelope with request_id | TENANCY_RESOLUTION=off in prod, observe in stage; zero diffs | flag off | M |
| P1-7 | `feat(league_manager): context middleware and SSE re-entry` | R17, R18 | league_manager/middleware/tenancy.py, liveticker/stream/views.py (EventStreamResponse.__aiter__) | context reset after a raising view; the stream generator sees the tenant; no leak into the next request | zero diffs | flag off | S |
| P1-8 | `feat(league_manager): enforcement middleware (observe / strict)` | R21, R54 | league_manager/middleware/tenancy.py, core/tenancy/sqlwatch.py (connection.execute_wrapper), metric tenancy_isolation_bypass_total, test_settings.py TENANCY_STRICT=True | unscoped() on a non-allowlisted route raises IsolationViolation when strict and logs in observe; assertNumQueries delta 0 | strict in tests only; prod observe; result of spike S2 attached | flag off | M |
| P1-9 | `feat(access): /api/me/leagues, /api/me/permissions and TenantModelAdmin` | R27, R54 | access/api/{views,serializers,urls}.py, league_manager/urls.py, access/admin_base.py | contract tests for both endpoints; ≤ 2 queries regardless of role count; TenantModelAdmin queryset scoped | new routes only; zero diffs on existing probes | revert | S |

### P2 · Identity & role backfill (8 PRs)

- **Entry:** P1 exit + D7 + D8
- **Exit:** Every authority holder has a UserRole; 0 ambiguous identity links; 0 duplicate SLT rows; shadow weekend: 0 widening disagreements
- **Flag:** `AUTHZ_SHADOW=on (log only)`

| PR | Title | R-ids | Touches | Tests | Gate | Rollback | Size |
|---|---|---|---|---|---|---|---|
| P2-1 | `fix(gamedays): unique SeasonLeagueTeam(season, league)` | R4 | gamedays/models.py:85-91, gamedays/migrations/00xx (merge duplicates, then UniqueConstraint) | merge migration on seeded duplicates keeps the union of teams; constraint violation; report command returns 0 | report_duplicate_season_league_teams = 0 on the prod clone after migration | reverse migration drops the constraint; merges are not split (documented) | S |
| P2-2 | `feat(gamedays,officials): nullable Person.user and Official.user` | R7 | gamedays/models.py:448, officials/models.py:20, migrations, officials/identity.py (acting_official_id can fall back to Official.user) | SET_NULL on user delete; uniqueness; identity fallback | schema only; zero diffs | reverse migration | S |
| P2-3 | `feat(access): audit_identity_links --league` | R7, R22 | access/management/commands/audit_identity_links.py, access/service/identity_matching.py | matched/ambiguous/unmatched per league on seeded data; never uses username; several UserProfiles → ambiguous; 20-char name truncation | report attached to the PR (counts only, no names) | revert | M |
| P2-4 | `feat(access): apply identity links from the reviewed audit` | R7 | audit_identity_links --apply | idempotent; refuses while ambiguous > 0; unmatched officials stay NULL | 0 ambiguous; unmatched list accepted by Chris | set the new FKs back to NULL | S |
| P2-5 | `feat(access): seed_roles_from_is_staff from a reviewed mapping` | R41, R42, R36, R22 | access/management/commands/seed_roles_from_is_staff.py | is_staff → mapped roles; team accounts (team_permission.py:22) → TEAM_MANAGER; UserPermissions Teammanager → TEAM_MANAGER; --dry-run report; 0 unknown users | every authority holder has an equivalent UserRole on the clone | delete UserRole rows | M |
| P2-6 | `feat(access): dual-write and is_staff derived from roles` | R42, R40 | access/signals.py, accounts/api.py:9-13 (RegisterAPI), league_manager/management/commands/seed_demo_data.py, seed_scorecard_demo.py | after seeding, authority and is_staff agree for every user; a role change takes effect on the next request without re-login | zero diffs on read probes | disconnect the signals | M |
| P2-7 | `refactor(teammanager,home): check_teammanager and team_for_user via UserRole` | R9, R36 | gamedays/models.py:384 (shim), teammanager/views.py:59 (missing parentheses), home/service/home_service.py:201-214 | red test pins the line-59 bug first; team_for_user resolves from TEAM_MANAGER role, username fallback removed | intended diff only for the line-59 fix | revert | S |
| P2-8 | `feat(access): shadow-read comparator and disagreement report` | R41, R43 | access/shadow.py, gamedays/service/team_permission.py, gamedays/permissions.py, gamedays/views.py (StaffOnlyMixin), gameday_designer/permissions.py, report_authz_disagreements command | outcome unchanged; disagreement logged and classified widening/narrowing; ≤ 1 extra cached query | one gameday weekend: 0 widening, all narrowing on the reviewed list | AUTHZ_SHADOW=off | M |

### P3 · Read isolation (12 PRs)

- **Entry:** P2 exit + gate 0b (D2, D3, D4) + export (P3-12) before a prod flip
- **Exit:** Per app: isolation suite green, queries ≤ +2, no unlisted unscoped(), intended-diff file matches
- **Flag:** `TENANCY_READ_<APP>`

| PR | Title | R-ids | Touches | Tests | Gate | Rollback | Size |
|---|---|---|---|---|---|---|---|
| P3-1 | `test(access): generative isolation suite over the tenancy matrix` | R53, R57, R49 | access/tests/isolation/ (parametrised from scripts/tenancy_matrix.txt) | the suite itself; rows xfail until their app's flag flips | runs in every shard that owns a tenant model | revert | M |
| P3-2 | `feat: nullable tenant columns for Tournament, LeagueRuleset, ScheduleTemplate` | R4, R12 | gamedays/models.py:497, league_table/models.py, gameday_designer/models.py + backfill migrations | backfill from related gamedays; NULL = cross-league / platform default | zero diffs | reverse migration | M |
| P3-3 | `perf(gamedays): composite tenant indexes` | R11 | migrations: Gameday (league, date), (league, season), (league, status); SeasonLeagueTeam teams through table | makemigrations; scripted EXPLAIN of the top 10 list views recorded in the PR | EXPLAIN shows the composite index chosen | reverse migration | S |
| P3-4 | `feat: public routes declared global with unscoped(reason)` | R16, R29, R49 | gamedays/api/snapshot.py, league_manager/sitemaps.py, share/views.py, liveticker views, journey/progress_view.py, journey/api/progress_views.py, access/routing.py | snapshot byte-identical + ETag parity; sitemap; widget; anonymous public-read published only | zero diffs | revert | S |
| P3-5 | `feat(gamedays): tenant-scoped gameday reads` | R19, R26, R44, R49, R54 | gamedays/models.py (Gameday + 7 children: tenant_field league / gameday__league), gamedays/api/views.py, gamedays/views.py; flat routes resolve the tenant from the object | isolation rows for 8 models; /api/gamedays/<id>/ outside membership → 404; queries ≤ +2 | TENANCY_READ_GAMEDAYS on in stage; intended-rbac-gamedays.json | flag off | M |
| P3-6 | `feat(gamedays,teammanager): derived team read scope` | R5, R6, R36 | Team queryset via SeasonLeagueTeam.teams_for, teammanager list views, team-create service adds SLT row | a team only in league B is invisible in A; season param; new team visible after create | same flag; intended diffs listed | flag off | M |
| P3-7 | `feat(league_table): tenant reads and league-points bridge` | R10, R44 | league_table/models.py (LeagueGroup, LeagueSeasonConfig, TeamPointAdjustments, OverrideOfficialGamedaySetting), aggregation via league__in | bridge does not widen default scope; national aggregation has constant queries | TENANCY_READ_LEAGUE_TABLE | flag off | M |
| P3-8 | `feat(passcheck): tenant reads, eligibility and team-relationship bridges` | R10, R44 | passcheck/models.py:107-153, passcheck/service/passcheck_service.py | EligibilityRule.eligible_in grants named access only; transfer visible to both tenants | TENANCY_READ_PASSCHECK | flag off | M |
| P3-9 | `feat(officials): assignment-scoped reads` | R37, R44 | officials/models.py (OfficialGamedaySignup via gameday), officials/views.py, officials/api/ | a referee sees assigned gamedays only; Official itself stays global | TENANCY_READ_OFFICIALS | flag off | M |
| P3-10 | `feat(journey,gameday_designer): tenant reads` | R44 | journey (user-scoped), gameday_designer ScheduleTemplate sharing vs league | isolation rows; shared templates still readable | per-app flags | flag off | S |
| P3-11 | `feat: explicit tenant for commands and the projector` | R22, R55, R58 | 15 management commands (--league or explicit loop), gameevents/service/projector.py:721, gameevents/service/append.py:210 | a command without --league fails loudly; a forged payload league is ignored by the projector | bypass checklist rows for commands and projectors | revert | M |
| P3-12 | `feat(access): export_league manifest` | R51 | access/management/commands/export_league.py | manifest + row counts for two tenants; no foreign rows | must merge before the first production flag flip | revert | M |

### P4 · Write authorization (9 PRs)

- **Entry:** P3 exit per app + D5 + D7
- **Exit:** Role × resource × action matrix green; cross-tenant write 403; admin isolation; bypass audit signed
- **Flag:** `AUTHZ_WRITE_<APP> (old check kept one release)`

| PR | Title | R-ids | Touches | Tests | Gate | Rollback | Size |
|---|---|---|---|---|---|---|---|
| P4-1 | `feat(gamedays): writes through can()` | R8, R34, R35, R41, R45 | gamedays/permissions.py, gamedays/views.py:205-734 (StaffOnlyMixin, 7 subclasses), gamedays/season_rollover_views.py:30,37, gamedays/api/views.py:378 | role matrix per action; cross-tenant write 403 with DB unchanged; old check still behind the flag | AUTHZ_WRITE_GAMEDAYS; intended diffs | flag off | M |
| P4-2 | `feat(gamedays): device-lock release by league admin` | R39 | gamedays/api/game_device_views.py:111-125, gamedays/api/game_views.py:365 (can_release_lock) | staff of another league 403; LEAGUE_ADMIN of the game's league 200; flag in the payload matches | same flag | flag off | S |
| P4-3 | `feat(core,officials): role-driven name obfuscation` | R38 | core/serializer_utils.py:16-37 (is_staff → reveal), officials/api/serializers.py, officials/views.py:191-195, 587, 603, 715-718 | serializer output per role; offd handled through its mapped role; no username comparison left | AUTHZ_WRITE_OFFICIALS | flag off | M |
| P4-4 | `feat(passcheck): writes and two-sided transfer approval` | R10, R45 | passcheck/views.py, forms.py, menu.py, service/passcheck_service.py, PlayerlistTransfer granted_by / created_at | approval needs authority for both teams; cross-tenant write 403 | AUTHZ_WRITE_PASSCHECK | flag off | M |
| P4-5 | `feat(officials): self-service and import writes through can()` | R37, R45 | officials/selfservice.py (16 sites), officials/import_views.py, service/official_service.py, service/signup_service.py | self-service per role; import limited to LEAGUE_ADMIN of the target league | AUTHZ_WRITE_OFFICIALS | flag off | M |
| P4-6 | `feat: remaining staff gates through can() (matchreport, journey, designer, dbaccess, help, home)` | R45, R52 | matchreport/views.py:111-202, journey/views.py:59-187, gameday_designer/permissions.py:18-34 + views/serializers, dbaccess/views.py:65, league_manager/help/registry.py, home/service/home_service.py | per view and role; dbaccess grant records the tenant of the data | per-app flags; split if > 700 lines | flag off | M |
| P4-7 | `feat(access): audited god mode` | R47, R48 | league_manager/middleware/tenancy.py, access/models.py AuditEvent, banner in league_manager/templates/includes/site_header.html | superuser without opt-in is tenant-scoped; with opt-in reads unscoped and writes an audit row; scope ends with the request | D5 recorded | revert | S |
| P4-8 | `feat(access): tenant-filtered Django admin` | R35, R52 | all admin.py modules (50 registrations) → TenantModelAdmin; dbaccess admin attribution | LEAGUE_ADMIN of A sees no B rows in the admin; gameevents admin stays read-only | admin isolation tests | revert | M |
| P4-9 | `test(access): tenant stamping property test and bypass audit sign-off` | R55, R58 | access/tests/test_stamping.py, docs bypass checklist | every write path (view, serializer, projector, command) stamps or fails | checklist signed for raw SQL, 15 commands, projectors, 50 admins, signals, offline replay | n/a | S |

### P5 · API surface (4 PRs)

- **Entry:** P4 exit per endpoint + D4
- **Exit:** Contract tests; snapshot byte-identical; deprecation plan published
- **Flag:** `none (additive routes)`

| PR | Title | R-ids | Touches | Tests | Gate | Rollback | Size |
|---|---|---|---|---|---|---|---|
| P5-1 | `feat(api): nested /api/leagues/<slug>/ routes` | R25, R30 | gamedays/api/urls.py, league_table api, league_manager/urls.py | contract tests for gamedays, teams, standings, official assignments; snapshot unchanged | additive; zero diffs on existing probes | revert | M |
| P5-2 | `feat(api): error envelope and deprecation headers on flat routes` | R26, R28 | core/tenancy/errors.py, REST_FRAMEWORK EXCEPTION_HANDLER in base.py | envelope shape; request_id in the same log line; Deprecation/Sunset headers | intended diff: error bodies | revert | S |
| P5-3 | `feat(api): per-tenant throttles for expensive aggregations` | R50 | standings rebuild and snapshot rebuild throttle classes | two tenants: one exhausts its budget, the other is unaffected | — | revert | S |
| P5-4 | `ci: views must declare tenant behaviour` | R31 | scripts/check_view_tenancy.py (AST, reuses the Phase 5 query-gate tooling) | undeclared ViewSet fails; is_global without a docstring fails | scope_coverage job | drop the step | S |

### P6 · Frontend & offline (5 PRs)

- **Entry:** P5 exit + D3 + D5
- **Exit:** Tests per role; eslint 0; offline replay across a tenant switch; no is_staff in frontend
- **Flag:** `per-app permission payload`

| PR | Title | R-ids | Touches | Tests | Gate | Rollback | Size |
|---|---|---|---|---|---|---|---|
| P6-1 | `feat(ls-client): tenant-keyed permissions module` | R60, R61 | packages/ls-client/src/permissions.ts + tests | vitest at 100 % thresholds; cache keyed by tenant; forged client permission still gets a 403 | frontend branch coverage gate | revert | S |
| P6-2 | `feat: league switcher in the session and tenant in the boot payload` | R59, R62 | league_manager/templates/includes/site_header.html, access view setting active_league, SPA boot payloads | E2E switch clears tenant caches; SPAs never infer the tenant from data | — | revert | M |
| P6-3 | `feat(templates): permission-driven menus` | R63 | 12 templates (22 is_staff sites), menu.py in gamedays, passcheck, matchreport, journey, gameday_designer; context processor | menu tests per role; no admin entry without a role | intended diff: menus | revert | M |
| P6-4 | `feat(gameday_designer): replace useIsStaff with permissions` | R60, R63 | gameday_designer/src/hooks/useIsStaff.ts, TemplateLibraryModal/* | vitest per role; eslint 0 | frontend branch coverage | revert | S |
| P6-5 | `feat(scorecard_v2): tenant-namespaced IndexedDB and outbox conflict rule` | R61, R64 | scorecard_v2/src/app/offline*, scorecard_v2/src/api | outbox replay after a tenant switch is rejected, not applied; DB names carry the tenant | offline scenario run on stage | revert | M |

### P7 · Deprecate & audit (5 PRs)

- **Entry:** P6 exit; remaining is_staff only seeds/tests/admin gate
- **Exit:** rg inventory matches; security audit signed; k6 within budget; docs updated
- **Flag:** `removal of old flags`

| PR | Title | R-ids | Touches | Tests | Gate | Rollback | Size |
|---|---|---|---|---|---|---|---|
| P7-1 | `refactor: drop Permissions, UserPermissions, check_teammanager, PermissionHelper` | R9, R46 | gamedays/models.py:384-412, gamedays/service/team_permission.py, team_permission_decorators.py, migration | rg finds no caller; migration drops the tables | — | restore from the reverse migration | S |
| P7-2 | `refactor: remove is_staff reads; is_staff only as the derived admin gate` | R41, R45, R46 | all remaining sites from the rg inventory | inventory test: is_staff only in seeds, tests and the admin gate | §10 inventory matches | revert | M |
| P7-3 | `refactor(api): remove flat tenant routes after the sunset date` | R26, R30 | gamedays/api/urls.py and others; /api/snapshot/ untouched | flat routes 410/404; nested routes green | sunset date passed; no client traffic in logs | revert | S |
| P7-4 | `test: security audit and 3-tenant k6 load test` | R56 | load-test-k6.js (heavy, youth, light league), audit report doc | p95 and error rate vs baseline; IDOR sweep of detail routes | Grafana comparison attached | n/a | M |
| P7-5 | `docs: RBAC ADR, architecture and help topics` | — | docs/topics/architecture/adr/00xx-multi-tenant-rbac.md, in-app /help/ topics | docs | — | revert | S |

---

## 4. Dependencies and ordering

| Item | State | Effect on RBAC | Ordering |
|---|---|---|---|
| #2612–#2622 (N1–N3) | merged 2026-11-29: shared kernel split into `core`, import-linter contracts, officials→matchreport inversion, one owner for the official identity, typed hook contracts, staff-only `RegisterAPI` | `core` is the home for tenancy primitives. `.importlinter` forbids `gamedays → access` (C1). `officials/identity.py` is the hook point for `Official.user`. `gamedays/service/registry.py` is the pattern for the policy port. `accounts/api.py:12` is a dual-write site. | Baseline |
| #2629–#2639, #2638 | merged: all apps on `packages/ls-client`, legacy clients deleted (L10) | Frontend guards and tenant-keyed caches go into `ls-client` once (P6-1) | Baseline |
| CI baseline (#2674) | master green again at `9d0e8bbcf` (release 6.4.1); #2674 itself still open | GHA `build-test-django` was red from 2026-11-27; RBAC PRs need it green | Satisfied |
| #2673 | open: Phase 5 plan — query gate, ESLint boundaries, size budget, verify commands. Equivalence *PENDING* (agent-stage tunnel unreachable) | The diff-scoped query gate will apply to every RBAC PR; R54 needs it anyway. P5-4 can reuse its AST tooling. Pending equivalence blocks the *flag-on* PRs from P3 on; P1/P2 can run equivalence locally. | Query gate before P3; tunnel back before the first flag flip |
| #2646–#2654 | open: chat-agent stack | Adds an authenticated data surface in `league_manager/chat_agent` that calls `home.service.home_service.team_for_user`, whose fallback is username == `Team.name` (`home/service/home_service.py:201-214`) | Either stack may merge first. If chat-agent is first, P1-6 adds its routes to the manifest and P2-7 moves `team_for_user` to roles. |
| #2601 | open: requirements | Source of R-ids and decisions | Merge with the §8 corrections; P0-1 records the decisions |
| Gate 0a | satisfied: D1, D6, D9-library | Unblocks P1 | Now |
| Gate D7 + D8 | open | The requirements put these under 0b, but P2 needs them | Before P2-1 / P2-5 |
| Gate 0b | open: D2, D3, D4 (and D5, D9-DB) | Gates P3; D3 is needed earlier for the P1-6 manifest | Before P3-4 |
| Shadow soak | — | R43: one gameday weekend in production with zero *widening* disagreements | Starts after P2-8 deploys, runs while P3 is reviewed, gates the first enforce flag |

**Critical path:** P1-1 … P1-8 (flags off) → D7/D8 → P2-1 … P2-8 → shadow weekend → 0b → P3-4,
P3-5 (first flag on in stage) → P3-12 export before any prod flip → per-app P3/P4 stacks → P5 → P6
→ P7. P0-2/P0-3, P1-9, P3-1 and P6-1 sit off the critical path.

---

## 5. Traceability R1–R64 → PR

Generated from the PR tables in §3; every requirement is covered by at least one PR. The flag
column marks requirements that conflict with the current code or with another requirement; §6
explains each.

| R | Requirement | Covered by | Phase | Flag |
|---|---|---|---|---|
| R1 | League is the tenant | P1-3 | P1 |  |
| R2 | UserRole single table + scope_key | P1-3 | P1 |  |
| R3 | Scope combinations constrained | P1-3 | P1 |  |
| R4 | Tenant key per owned table | P0-2, P2-1, P3-2 | P0, P2, P3 |  |
| R5 | Team scope derived via SeasonLeagueTeam | P3-6 | P3 |  |
| R6 | Optional Team.home_league hint | P3-6 | P3 | **n/a**: Only applies if D2 adopts home_league |
| R7 | Person.user / Official.user + audited backfill | P2-2, P2-3, P2-4 | P2 | **data**: C9: field lengths, several profiles |
| R8 | Author = ownership, not authority | P1-5, P4-1 | P1, P4 |  |
| R9 | Retire Permissions / UserPermissions / check_teammanager | P2-7, P7-1 | P2, P7 |  |
| R10 | Cross-tenant bridges with audit columns | P3-7, P3-8, P4-4 | P3, P4 |  |
| R11 | Composite tenant indexes | P3-3 | P3 |  |
| R12 | NOT NULL tenant keys after backfill | P0-2, P3-2 | P0, P3 |  |
| R13 | Resolution precedence | P1-6 | P1 | **conflict**: C3: token claim and subdomain do not exist |
| R14 | Conflicting sources → 403 | P1-6 | P1 |  |
| R15 | Unknown 404 · no membership 403 · public-read | P1-6 | P1 |  |
| R16 | Global route manifest | P1-6, P3-4 | P1, P3 |  |
| R17 | contextvars context with reset | P1-1, P1-7 | P1 |  |
| R18 | Async and streaming context | P1-1, P1-7 | P1 |  |
| R19 | Opt-in TenantScopedManager, loud failure | P1-2, P3-5 | P1, P3 |  |
| R20 | unscoped() is the only escape | P0-3, P1-2 | P0, P1 |  |
| R21 | Enforcement middleware (bypass detection) | P1-2, P1-8 | P1 |  |
| R22 | Commands / projectors take an explicit tenant | P2-3, P2-5, P3-11 | P2, P3 |  |
| R23 | Raw SQL forbidden and audited | P0-3 | P0 |  |
| R24 | No tenant → 400 / redirect | P1-6 | P1 |  |
| R25 | Nested /api/leagues/<slug>/ routes | P5-1 | P5 |  |
| R26 | Flat routes resolve the tenant from the object | P3-5, P5-2, P7-3 | P3, P5, P7 |  |
| R27 | /api/me/leagues + /api/me/permissions | P1-9 | P1 | **moved**: Delivered in P1, not P5 |
| R28 | Machine-readable error envelope | P1-6, P5-2 | P1, P5 |  |
| R29 | Snapshot unchanged, reference unscoped() | P3-4 | P3 |  |
| R30 | No /api/v2 for tenancy | P5-1, P7-3 | P5, P7 |  |
| R31 | Views declare tenant behaviour | P5-4 | P5 |  |
| R32 | Exactly five roles | P1-3 | P1 |  |
| R33 | No Django model permissions for tenancy | P1-4 | P1 |  |
| R34 | Public-read first, then role + object | P1-4, P4-1 | P1, P4 |  |
| R35 | One kernel can() | P1-4, P4-1, P4-8 | P1, P4 |  |
| R36 | TEAM_MANAGER per team, league per season | P1-5, P2-5, P2-7, P3-6 | P1, P2, P3 |  |
| R37 | REFEREE by assignment | P1-5, P3-9, P4-5 | P1, P3, P4 |  |
| R38 | Role-driven field obfuscation | P4-3 | P4 |  |
| R39 | Device-lock release by LEAGUE_ADMIN | P4-2 | P4 | **path**: C7: lives in game_device_views.py |
| R40 | Role changes audited, effective next request | P1-3, P2-6 | P1, P2 |  |
| R41 | Five-stage migration ladder | P2-5, P2-8, P4-1, P7-2 | P2, P4, P7 |  |
| R42 | Write stage: dual-write | P2-5, P2-6 | P2 |  |
| R43 | Shadow-read stage | P2-8 | P2 | **conflict**: C2: gate must be zero widening |
| R44 | Enforce-read per app | P3-5, P3-7, P3-8, P3-9, P3-10 | P3 |  |
| R45 | Enforce-write per app | P4-1, P4-4, P4-5, P4-6, P7-2 | P4, P7 |  |
| R46 | Deprecate legacy | P7-1, P7-2 | P7 | **conflict**: C10: admin needs is_staff |
| R47 | Audit writes and denials | P1-3, P4-7 | P1, P4 |  |
| R48 | Explicit god mode | P4-7 | P4 |  |
| R49 | Cross-tenant not enumerable | P3-1, P3-4, P3-5 | P3 |  |
| R50 | Per-tenant throttles | P5-3 | P5 |  |
| R51 | Per-tenant export / delete | P3-12 | P3 | **moved**: C4: P3 instead of P5 |
| R52 | Secrets global; dbaccess attributed | P4-6, P4-8 | P4 |  |
| R53 | Isolation tests per model | P3-1 | P3 |  |
| R54 | Query budget: at most +2 cached | P1-8, P1-9, P3-5 | P1, P3 | **conflict**: C5: D4 loop scales with leagues |
| R55 | Bypass audit | P0-3, P3-11, P4-9 | P0, P3, P4 |  |
| R56 | Load test ≥ 3 tenants incl. youth | P7-4 | P7 |  |
| R57 | Generative isolation suite | P3-1 | P3 |  |
| R58 | Tenant stamping property test | P3-11, P4-9 | P3, P4 |  |
| R59 | Tenant in route or boot payload | P6-2 | P6 |  |
| R60 | Cosmetic UI guards from /api/me/permissions | P6-1, P6-4 | P6 |  |
| R61 | Client caches keyed by tenant | P6-1, P6-5 | P6 |  |
| R62 | League switcher | P6-2 | P6 |  |
| R63 | Permission-driven menus | P6-3, P6-4 | P6 | **count**: C6: 12 templates / 22 sites |
| R64 | Offline writes rejected after tenant switch | P6-5 | P6 |  |

---

## 6. Code drift, conflicts and gaps

Measured on `a34514c7a` with the counting commands from §2 of the requirements.

| # | Finding | Evidence | Consequence |
|---|---|---|---|
| C1 | **Layering conflict.** §5.1 of the requirements lets `gamedays` import `access.context/permissions/querysets` while `access.models` imports `gamedays.models`: a package cycle. The `.importlinter` layers contract (since #2621) allows `gamedays` to import only `gameevents` and `core`. | `.importlinter` layers block; `core` imports no app | Split it. `core/tenancy/` holds the context, `TenantScopedManager`, the policy port, the DRF adapter and the errors, and imports no app. `access` (models, policy implementation, `/api/me`) joins the top sibling group and registers its policy in `ready()`, like the gamedays hook registry, with a startup system check. Middleware stays in `league_manager` (composition root). |
| C2 | **R43's gate cannot be met as written.** "Zero disagreements" between the kernel and `is_staff` is impossible by design: staff of league A lose access to league B. | R43, D7 | Gate on zero *widening* disagreements, plus every *narrowing* one on the reviewed mapping list (P2-8). |
| C3 | **R13 sources 4 and 5 do not exist.** Knox tokens are opaque DB rows with no claims; LeagueSphere has no tenant subdomains. | `knox` in `INSTALLED_APPS`; single host | Resolve from URL kwarg, header and session only. Keep "token-bound league" as a future extension. |
| C4 | **R51 is ordered too late.** The export "SHALL exist before tenancy ships", but the requirements put it in P5, after P3 ships tenancy. | R51, §6 | Moved to P3-12, the gate before the first production flag flip. |
| C5 | **D4 loop vs R54.** A `tenant_scope()` loop makes query counts scale with the number of leagues. | D4, R54 | One query over an explicit league set. |
| C6 | **`is_staff` grew:** 168 occurrences in 35 files, not 144 in 30. New or unlisted: `officials/selfservice.py` (16), `core/serializer_utils.py` (6), `gamedays/service/team_permission.py` (6), `home/service/home_service.py` (5), `league_manager/help/registry.py`, `dbaccess/views.py:65`. Templates: 22 sites in 12 files, not 11. | `rg -o is_staff -g '*.py' -g '!**/tests/**'` | P4-5 and P4-6 cover the new sites. §10 of the requirements needs them; B1 should be re-measured in P0-1. |
| C7 | **Moved code.** `league_manager/utils/view_utils.py` no longer exists; `PermissionHelper` (username == `Team.name`) lives in `gamedays/service/team_permission.py:13-32`, with a decorator in `team_permission_decorators.py`. Device-lock release is `GameDeviceLockAPIView` in `gamedays/api/game_device_views.py:111-125`, not `game_views.py`. | file listing | B7, B8, R39 and the §10 checklist cite stale paths. |
| C8 | **A username-as-identity site B8 misses:** `team_for_user` falls back to `Team.objects.filter(name=user.username)`, and the open chat-agent PR now consumes it. | `home/service/home_service.py:201-214` | P2-7. R7 forbids username identity, so the fallback goes. |
| C9 | **R7 matching has a data-shape trap.** `UserProfile.firstname/lastname` are `max_length=20`, `Person` uses 50. `UserProfile.birth_date` is a date, `Person.year_of_birth` an int. A user can have several profiles. The roster join runs through `passcheck.Playerlist → Player → Person`. | `gamedays/models.py:365-375, 448-461`, `passcheck/models.py:11-25` | P2-3 compares names prefix-tolerantly, counts multiple profiles as *ambiguous*, never uses the username. |
| C10 | **Django admin needs `is_staff`.** R46's "remove entirely" is not viable without a custom `AdminSite`. | Django admin `has_permission` | D7: `is_staff` is set from roles (P2-6, P7-2). |
| C11 | **The requirements do not mention the equivalence harness**, yet every remediation phase is gated on "equivalence report clean". | `scripts/equivalence/`, roadmap phases 0c–5 | Every PR states its expectation: zero diffs with flags off, or a committed intended-diff file with a flag on. |
| C12 | **Counts drifted.** 15 management commands, not 14. `admin.py` has 50 registrations once `@admin.register` is counted, not 24. The 4 raw-SQL sites and 59 models are unchanged. | `rg` per §2 | The bypass audit (R55) and TenantModelAdmin rollout (P4-8) are sized on 15 and 50. |
| C13 | **The `check_teammanager` bug is still live:** `user.check_teammanager` without parentheses is always truthy. | `teammanager/views.py:59` | P2-7 pins it with a failing test first. It is a real authorization bug, worth fixing ahead of RBAC. |

---

## 7. Risks and first steps

### Start now

- Open **P1-1** (core tenancy context) and **P0-2** (tenancy coverage check). Both are inert and need no decisions.
- **D8 data check:** clone prod to stage with `ls_db_sync`, then run `python manage.py report_duplicate_season_league_teams`.
- **D7 mapping proposal:** read-only query on the clone — `is_staff` and superusers, `Gameday.author` per league, team accounts (username == `Team.name`), `UserPermissions` "Teammanager", `offd`. Review the CSV; it stays out of git.
- **Decision slot** for D7, D2 and D3 this week. D4 and D5 can follow before P3-7 and P4-7.

### Spike first

- **S1 Layering (½ day):** stub `core/tenancy` and `access`, run `lint-imports`, prove the policy-port registration and system check. Confirms C1 before P1-3.
- **S2 Bypass detection (1–2 days):** prototype `connection.execute_wrapper` on the 10 heaviest endpoints; measure the false-positive rate of "tenant table without a `league_id` predicate" and the per-statement overhead. This is R21's riskiest assumption. If the SQL check is too noisy, fall back to manager-only detection and accept the gap.
- **S3 Identity data (1 day):** count matched / ambiguous / unmatched rows on the clone under the R7 rules. If most rows are ambiguous, P2's estimate doubles.

### Risks

| Risk | Likelihood · impact | Mitigation |
|---|---|---|
| K14 Decisions stall the programme | high · medium | P1 needs only gate 0a; only D7, D2, D3 are asked for first, each with a default |
| K3 Staff over- or under-granted mid-season | high · high | Reviewed CSV, shadow-read split into widening/narrowing, per-app flags, no enforcement flips on peak weekends |
| N1 Equivalence tunnel down when flags flip | medium · high | P1/P2 are inert and run equivalence locally; flag-on PRs wait for the agent stage (#2673: PENDING) |
| N2 `execute_wrapper` heuristic is noisy | medium · medium | Spike S2; production in observe mode; strict only in tests until the metric is zero |
| N3 Parallel stacks (chat-agent, Phase 5) touch the same seams | medium · medium | Route manifest and view-declaration check (P5-4) catch new routes; small PRs, rebase per stack |
| K1 A forgotten filter leaks data | medium · critical | `TenantContextMissing`, generative suite over the coverage matrix, enforcement middleware |
| K9 Offline outbox replays into the wrong league | medium · high | P6-5 rejects the write, with a replay test across a league switch |

---

## 8. Suggested changes to the requirements document

- **§5.1:** replace the import rules with the `core/tenancy` + `access` split (C1). Add `access` to `.importlinter` `root_packages` and the top layer, not to `BOUNDARY_MODULES` in `check_app_boundaries.py`.
- **R13:** drop sources (4) Knox token claim and (5) subdomain, or mark them as future work (C3).
- **R43 and §6.1:** gate on zero *widening* disagreements plus a reviewed list of intended narrowing (C2).
- **R46 and D7:** `is_staff` stays as the Django-admin gate, set from roles (C10).
- **R51:** move the export path into Phase 3 as the gate before any production flag flip (C4).
- **D4:** replace "`tenant_scope()` in a loop" with one query over an explicit league set (C5).
- **R27:** deliver `/api/me/permissions/` in Phase 1 next to `/api/me/leagues/`; the kernel exists by then and the frontend can start early.
- **B1, B8, B12, B16, R39, R63, §10:** update counts and paths (C6, C7, C12). Add `officials/selfservice.py`, `home/service/home_service.py:201-214`, `core/serializer_utils.py`, `dbaccess/views.py:65` and `league_manager/help/registry.py` to the conversion checklist.
- **R7:** add the field-length and multiple-profile rules (C9).
- **§6 / §7:** add equivalence as an exit criterion for every phase (C11); note that P2 needs D7 and D8 before gate 0b, and that D3 is needed for the P1 manifest.
- **R6:** mark it "applies only if D2 adopts `home_league`".

Line numbers are on `a34514c7a` and will move; the function and class names are the stable reference.

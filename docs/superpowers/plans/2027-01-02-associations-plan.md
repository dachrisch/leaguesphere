# Associations (Verbände) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Each task below maps 1:1 to a GitHub issue (A1–A14) under the tracking epic; implement them as stacked PRs in dependency order.

**Goal:** Make associations first-class entities — profile + hierarchy (IFAF → AFVD → Landesverbände), league/club ownership, a public club-style dashboard, an association-wide officials list, and a Verbandsadmin role that appoints roles within its reach without editing content.

**Architecture:** Four phased stacks. (1) Data model + seed in `gamedays`. (2) Public server-rendered dashboard in `teammanager` over split read services (gamedays/roster/officials), mirroring the club pages. (3) Two presets on the existing grant scope `association:<id>` + a documented R66 delegation exception in `access`/`core`, then association edit/history. (4) The officials list widened to registered ∪ deployed officials with grouping and league-admin scoping. Builds on the RBAC kernel stabilized by branch `fix/3470-rbac-test-findings`.

**Tech Stack:** Django 6.1 (server-rendered templates, gettext i18n), MariaDB/MySQL, pytest (+xdist), Bootstrap/option-D chrome. No new React app.

**Spec:** this document (design + decisions below). Tracking epic + issues A1–A14 on `dachrisch/leaguesphere`.

## Global Constraints

- TDD RED→GREEN→REFACTOR; write the failing test first.
- Every DB-touching test asserts query count (`assertNumQueries`); count must not grow with result-set size.
- 100% branch coverage of every created/changed/moved function (`scripts/check_branch_coverage.py`); pragmas need an inline reason.
- New source files ≤ 900 lines; changed files must not newly cross 900 (`scripts/check_source_size_budget.py`); allowlist may only shrink.
- No changed Python function may newly reach radon grade E (`scripts/check_complexity_budget.py`).
- `black .` clean; frontend `npm run eslint` zero errors only if JS touched.
- Import-linter contracts: `league_manager` composition root (no app imports it); `core` kernel imports no app; `gamedays` must NOT import consumer apps (`roster`, `officials`, `teammanager`); only `gamedays`↔`gameevents` cross-app edge. No `import_module` routing around contracts.
- i18n: semantic gettext keys, `de` exact user text + `en` translation, no empty/fuzzy; update via `python3 scripts/update_i18n_catalogs.py --app <app>`, never `makemessages` by hand.
- Scoped CI: update `.circleci/scope-mapping.txt`/`scope-exclude.txt` when adding files/rules; `python3 scripts/check_scope_coverage.py`.
- Grant writes only through `Grant.objects.grant()/revoke()` (audited); raw `delete()`/identity `save()` refused. Every grant/revoke writes `RoleAudit`.
- Kernel: object-bound `can()`, one grants query per request cached on the actor; `decide()` off/shadow/on rollout; MariaDB `scope_key` derived non-null + CHECK-constraint pattern.
- Conventional commits, signed (`git commit -s`); feature branches, never commit to `master`; PRs to `dachrisch/leaguesphere` base `master`.
- Verify on staging before merge.

## Already on `master` (checked at f88a0d5)

ad13a22 added the association scope for Flag & Fun. Build on it, do not recreate it:

- `access/actions.py`: `ASSOCIATION` scope type, `ASSOCIATION_PRESETS`, `association_id` in `scope_type_of`/`scope_key_of`; `people.manage` grantable at association scope; preset `ASSOCIATION_MANAGER` ("Landesverband Flag & Fun", `flagfun.manage`).
- `access/models/grant.py` + migration `0012_association_scope`: `Grant.association` (PROTECT), scope_key, CHECK constraints, identity fields.
- `access/policy.py`, `core/authz/port.py`: `Held.association_id`, `Scopes.association_ids`, `scopes_for`, association last-holder protection in `check_revoke`; `_matches` reaches the association itself and, for `flagfun.manage` only, rows with an `association_id`.
- Roles UI: `/access/people/association/<pk>/` (`AssociationRolesView`, `access-roles-association`), scope-picker option, association search, `roles.scope_of` and role queries. No rollout gate, no invitations or join links.
- Tests: `access/tests/test_association_scope.py`. ADR 0031 describes the scope.

## Review Focus (uncovered failure modes most likely to bite)

1. **Cross-association privilege leak** — an AFVBy Verbandsadmin must NOT appoint roles or edit anything in AFCVNRW or its entities; a parent appoints only DIRECT children's admins, never reaches into a child's leagues/clubs. Pin with a reach-matrix test (A9/A10).
2. **R66 exception over-reach** — the association role-manager exception must apply ONLY to association-scoped `people.manage` grantors within their reach; league/club/team grantors keep strict R66 (must hold every granted action). Pin: a league admin without `club.manage` still cannot grant CLUB_MANAGER (A10).
3. **Shared-account escalation (D42)** — an association account (username = abbr) must never receive `people.manage`/ASSOCIATION_ADMIN, even via the new preset or a combined bulk write. Pin: `refuse_shared_people_manage` covers ASSOCIATION_ADMIN (A9/A11).
4. **Last-holder lockout** — removing the last `people.manage` holder of an association must be refused (mirrors league/club). Pin: association last-holder test (A10).
5. **Officials name leak via the widened list** — the registered ∪ deployed union and the "show all licenses" filter must never reveal a masked name to a visitor without reach; league-admin scoping restricts rows to their league's teams; search must not leak masked names. Pin: masking + scoping tests on the union queryset (A13).
6. **Representative club leaks into public lists** — a flagged representative club and its teams must stay out of the club directory, venue map, omnisearch and DAL autocomplete, but appear on the association dashboard. Pin: visibility tests across every `public_clubs` consumer (A3).
7. **Access gap after the D38 migration** — the current officials list checks `officials.manage` without an object (`_department_reveals`, `officials/views.py`), which an association-scoped grant never matches. Migrating first takes unmasked names, e-mails and course sign-ups from the association accounts wherever `officials-dept` is on. Pin: a migrated account still sees its own association's list unmasked, another association's masked (A11/A13).
8. **Live Flag & Fun page hidden by the new switch** — the association roles page is in use without a rollout gate. Pin: with `associations` off, it still opens and `ASSOCIATION_MANAGER` can still be granted (A11).

## Decisions (agreed with owner)

- **Two presets, separated from day one**, built from existing actions: `ASSOCIATION_ADMIN` "Verbandsadmin" = {association.manage, people.manage, officials.read_unmasked}; `ASSOCIATION_OFFICIALS` "Verbands-Schiedsrichterkoordination" = {officials.manage, officials.read_unmasked}. Shared abbr-accounts get ASSOCIATION_OFFICIALS only (D42); personal users get ASSOCIATION_ADMIN.
- **Existing `ASSOCIATION_MANAGER` stays** (Flag & Fun, `flagfun.manage`), with key and labels clearly distinct from ASSOCIATION_ADMIN. An ASSOCIATION_ADMIN may grant and revoke it on its own association and direct children, never to itself, and does not get `flagfun.manage`. System admins keep the right.
- **Delegation reach of ASSOCIATION_ADMIN at X** (documented R66 exception): (a) association presets, including the existing `ASSOCIATION_MANAGER`, on DIRECT CHILD associations (target.parent == X) and on X itself (colleagues, never self; appointed by sysadmin, parent admin, or same-association admin); (b) LEAGUE_ADMIN on leagues with League.association == X; (c) CLUB_MANAGER/TEAM_MANAGER/SCOREKEEPER/league-scoped officials grants on clubs with Club.association == X and their teams (D32 current-season rule for team presets stays). NO role management inside child associations' entities. NO content editing anywhere.
- **Content editing unchanged**: DFFL league admin can edit Munich Spatzen via league-scope club.manage / club_league_ids.
- **Aggregation**: officials = registered ∪ deployed (Official.team among current-season teams of owned leagues); gamedays/key figures/upcoming = owned leagues' gamedays ∪ gamedays where member clubs'/representative teams' teams play (drafts hidden); clubs section = member clubs only (Club.association == X), hidden when empty (AFVD); categories/players follow member + representative team set; child associations get cards + nav.
- **Officials list license semantics (owner answer)**: DEFAULT stays valid-license-only (existing behavior preserved); a filter reveals the rest (all / unlicensed). Nothing removed; widening is opt-in.
- **National teams**: one flagged representative club per association (Club.is_representative), e.g. "Deutschland (AFVD)" with U19/U17/men/women; hidden from public lists, shown on association dashboard; sysadmin-managed via Django admin initially. Team.save()/roster/§59 untouched.
- **Moodle report stays platform-only**; association-scoped officials.manage opens the association list unmasked + course sign-ups, not the cross-league report.
- **Rollout**: new PLATFORM area `associations` (sys row, off/shadow/on) gates association.manage + the new presets on the association roles page; the page itself and `ASSOCIATION_MANAGER` grants keep working while it is off; public dashboard needs no switch.
- **D38 migration**: seeded abbr-account grants move from platform OFFICIALS_COORDINATOR to association-scoped ASSOCIATION_OFFICIALS (audited, by=SYSTEM, source seed_roles); offd keeps platform. Deliberate narrowing. Runs only after A13, unless A11 makes the current officials list check the association.
- **D39 unchanged**: `association_league_ids` (participation, template sharing) stays distinct from ownership.
- **URLs/wording**: `/association/<slug>/` (matches `/club/`), nav "Verbände"; dashboard subnav Ligen / Mitgliedsverbände / Vereine / Schiedsrichter. No association join-links (invitations only). Parent changes sysadmin-only.
- **Data reality**: 19 associations exist (no AFVD/IFAF); DFFL teams registered to Landesverbände; 189 teams / 134 clubs have NULL association. Ownership/backfill is explicit + owner-reviewed, never auto-derived. LUX/SAFV/BAFL → IFAF; German Landesverbände → AFVD → IFAF (confirm at implementation).

## File Structure

**Stack 1 — gamedays**
- Modify `gamedays/models/__init__.py` (Association fields, League.association) — watch 900-line budget; split Association into `gamedays/models/association.py` if needed (mirror club.py split).
- Create `gamedays/models/association.py` (Association, AssociationHistoryEntry) if split.
- Modify `gamedays/models/club.py` (is_representative).
- Modify `gamedays/constants.py` (ASSOCIATION_HISTORY_ACTIONS).
- Create `gamedays/service/association_history_service.py`.
- Modify `gamedays/service/club_visibility.py` (representative exclusion).
- Modify `gamedays/admin.py` (Association admin, League.association field).
- Create `gamedays/management/commands/seed_associations.py`.
- Migrations.

**Stack 2 — services + teammanager**
- Create `gamedays/service/association_metrics.py` (owned leagues, member clubs, children, gameday union — pure gamedays queries).
- Create `roster/service/association_roster_metrics.py` (player/sideline counts).
- Create `officials/service/association_officials_metrics.py` (registered ∪ deployed counts + license breakdown).
- Create `teammanager/association_index.py`, `association_detail.py`.
- Create `teammanager/templates/association_*.html` + partials (reuse club card markup).
- Modify `teammanager/menu.py` (Verbände entry), `teammanager/urls.py`, root URLconf mount.

**Stack 3 — access/core**
- Modify `access/actions.py` (association.manage, two presets, association scope for the officials actions, ACTION_AREA, PLATFORM_AREAS).
- Modify `access/models/invitation.py`, `access_request.py` (association FK + scope_key + CHECKs); `grant.py` only for the new preset choices and constraints.
- Modify `access/policy.py` (_association_rule, _matches, _covers, _holds_preset, check_grant/check_revoke).
- Modify `access/predicates.py` (association predicates).
- Modify `officials/service/visibility.py`, `name_masking.py`, `officials/models.py` visible_to (association_ids consumers).
- Modify `access/service/rollout.py` (Association special-case), `roles.py` (preset options, revoke rule), `seed.py` (D38), `requests.py`/`request_hub.py`.
- Modify `access/views/roles.py` (AssociationRolesView: new presets, invitations).
- Create `teammanager/association_edit.py`, `association_history.py` + templates.
- Modify ADR `docs/topics/architecture/adr/0031-rbac-grant-model.md` + requirements role matrix.

**Stack 4 — officials**
- Create/extend `officials/service/association_officials.py` (union queryset, grouping, license filter).
- Modify `officials/views.py` (OfficialAssociationListView v2), `officials/urls.py` (new URL + redirects).
- Modify `teammanager/urls.py` mount `/association/<slug>/officials/`.

**Docs/help (A14)**
- Create `docs/topics/features/associations/overview.md`; update module AGENTS.md; in-app help topic + screenshot (add-help-topic skill).

---

## Task A1: Association profile, hierarchy & history (Stack 1)

**Files:** Create `gamedays/models/association.py` (or extend `models/__init__.py`), `gamedays/service/association_history_service.py`; modify `gamedays/constants.py`, `gamedays/admin.py`; migration; test `gamedays/tests/test_association_model.py`, `test_association_history.py`.

**Interfaces / Produces:**
- `Association`: `abbr` (existing unique), `name`, `slug` (SlugField max_length=100, unique, blank, auto via `unique_slug`), `logo` (ImageField upload_to="association_logos", blank, null), `homepage/facebook/instagram/youtube` (URLField max_length=500, blank, default "", validators=[validate_club_homepage]), `parent` (FK "self", null, blank, on_delete=PROTECT, related_name="children"), `updated_at` (BumpUpdatedAtOnSaveMixin). `clean()` refuses parent cycles and self-parent.
- `AssociationHistoryEntry`: association FK CASCADE related_name="history", actor FK User SET_NULL null, action CharField(40) choices ASSOCIATION_HISTORY_ACTIONS, changes JSONField default dict, note TextField blank, created_at auto_now_add; Meta ordering ["-created_at"].
- `AssociationHistoryService.record(*, actor, action, association, changes, note="")` — single append choke point (mirror ClubHistoryService).

- [ ] Write failing tests: slug auto-generation; parent cycle refused in clean(); social URL validation; history record appends one row with actor/action/changes; `updated_at` bumps on save.
- [ ] Run → FAIL.
- [ ] Implement model + service + constants + admin registration.
- [ ] Run → PASS (assertNumQueries on history/list reads).
- [ ] `black .`, i18n catalog, commit `feat(gamedays): association profile, hierarchy and history`.

## Task A2: League ownership FK (Stack 1)

**Files:** Modify `gamedays/models/__init__.py` (League.association), `gamedays/admin.py`; migration; test `gamedays/tests/test_league_association.py`.

**Interfaces / Produces:** `League.association` = FK "gamedays.Association", null=True, blank=True, on_delete=PROTECT, related_name="leagues". `association_league_ids` (D39) unchanged.

- [ ] Failing test: league can hold an association; nullable; PROTECT blocks association delete with leagues; D39 participation rule still returns the same leagues (regression).
- [ ] Run → FAIL → implement FK + admin field → PASS.
- [ ] Commit `feat(gamedays): add League.association ownership FK`.

## Task A3: Representative clubs (Stack 1)

**Files:** Modify `gamedays/models/club.py` (is_representative), `gamedays/service/club_visibility.py`; migration; test `gamedays/tests/test_representative_club.py`.

**Interfaces / Produces:** `Club.is_representative` BooleanField default False. `public_clubs()` excludes representative clubs; `public_teams()` excludes their teams (new `representative_team_q`). Consumers verified: `team_repository_service.get_club_directory`, `venue_map`, `navigation_api`, `journey/api/club_metrics`, `league_manager/dal/views`, `teammanager/team_edit`.

- [ ] Failing tests: representative club hidden from public_clubs and every consumer; its teams hidden from public_teams; non-representative unaffected; Team.save()/§59 unchanged.
- [ ] Run → FAIL → implement flag + visibility → PASS (flat query counts).
- [ ] Commit `feat(gamedays): representative-club flag and public visibility`.

## Task A4: seed_associations command (Stack 1)

**Files:** Create `gamedays/management/commands/seed_associations.py`; test `gamedays/tests/test_seed_associations.py`.

**Interfaces / Consumes:** A1 Association, A2 League.association. **Produces:** idempotent command creating IFAF + AFVD, setting parents (German Landesverbände → AFVD → IFAF; LUX/SAFV/BAFL → IFAF), explicit league→association mapping (DFFL* + AFVD Schul Flag Bowl → AFVD; pure state leagues → their Landesverband; ambiguous regional leagues left NULL), `--dry-run`, and an unassigned report (leagues/teams/clubs with NULL association). OHNE placeholder: no parent, excluded from public index.

- [ ] Failing tests: creates hierarchy idempotently (second run no-op); mapping applied; ambiguous leagues stay NULL; dry-run writes nothing; report lists unassigned; OHNE excluded.
- [ ] Run → FAIL → implement → PASS.
- [ ] Commit `feat(gamedays): seed_associations hierarchy and league mapping`.

## Task A5: Association read services (Stack 2)

**Files:** Create `gamedays/service/association_metrics.py`, `roster/service/association_roster_metrics.py`, `officials/service/association_officials_metrics.py`; tests in each app.

**Interfaces / Consumes:** A1–A3. **Produces:**
- gamedays: `owned_leagues(assoc)`, `member_clubs(assoc)`, `child_associations(assoc)`, `association_gamedays(assoc, season)` (owned ∪ participation, drafts hidden), `upcoming_gamedays(assoc, limit=3)`, `last_completed_gameday(assoc)`, `representative_teams(assoc)`.
- roster: `association_category_counts(assoc)` (teams/players/sideline per category bucket over member + representative teams).
- officials: `association_officials_queryset(assoc, year, *, license_filter="valid")` (registered ∪ deployed; default valid-only), `association_license_breakdown(assoc)` (Gesamt/F1–F4/ohne Lizenz).

- [ ] Failing tests: each helper flat query count (assertNumQueries), independent of row counts; AFVD world (no member clubs) returns empty club set but owned-league gamedays; license_filter default valid-only, "all" widens.
- [ ] Run → FAIL → implement (respect layering: gamedays imports no roster/officials) → PASS.
- [ ] Commit `feat: association read services (gamedays/roster/officials)`.

## Task A6: /association/ index + nav (Stack 2)

**Files:** Create `teammanager/association_index.py`, template; modify `teammanager/menu.py`, `urls.py`, root URLconf; test `teammanager/tests/test_association_index.py`.

**Interfaces / Consumes:** A5. **Produces:** public `/association/` (`association-list`) card index (logo or diagram-3, name, abbr, counts), OHNE hidden; "Verbände" menu entry via get_menu_items → catalogue/omnisearch.

- [ ] Failing tests: index public (anonymous 200); cards render; OHNE hidden; menu entry present; flat queries.
- [ ] Run → FAIL → implement → PASS.
- [ ] Commit `feat(teammanager): public association index and Verbände nav`.

## Task A7: Association dashboard page (Stack 2)

**Files:** Create `teammanager/association_detail.py`, `templates/association_detail.html` + partials; modify urls; test `teammanager/tests/test_association_detail.py`.

**Interfaces / Consumes:** A5, A6. **Produces:** public `/association/<slug>/` (`association-detail`): header (logo/diagram-3, name, edit+history buttons HIDDEN until A12), social links, key figures, upcoming ≤3 + last recap, category section 1:1 club, child-association cards, owned-league cards (name, teams this season, gamedays this season, next gameday), member-club cards 1:1 /club/ (hidden when none), representative-team cards, officials license cards (counts public; click-through gated). `/association/<slug>/officials/` arrives with A13; until then link to the current `/officials/<abbr>/list/`.

- [ ] Failing tests: anonymous 200; officials names masked without reach; AFVD empty member-clubs section hidden; league/child/club cards present; flat query count; draft gamedays hidden.
- [ ] Run → FAIL → implement (reuse club partials, option-D chrome, no second header) → PASS.
- [ ] Commit `feat(teammanager): public association dashboard`.

## Task A8: Association grant scope (Stack 3)

**Files:** Modify `access/models/invitation.py`, `access_request.py`; migration; extend `access/tests/test_association_scope.py` (exists).

**Already done:** everything for `Grant` (see "Already on `master`").

**Interfaces / Produces:** `Invitation.association`/`AccessRequest.association` FK (CASCADE matching siblings) + scope_key + CHECK constraints; invitations and access requests accept an association scope.

- [ ] Failing tests: association invitation and request derive scope_key; multi-scope refused; preset scope shape enforced; accepting or approving writes an audited association grant.
- [ ] Run → FAIL → implement → PASS.
- [ ] Commit `feat(access): association scope for invitations and access requests`.

## Task A9: Presets, policy reach & Scopes (Stack 3)

**Files:** Modify `access/actions.py` (presets + association.manage + ACTION_AREA), `access/models/grant.py` (preset choices and constraints, migration), `access/policy.py`, `access/predicates.py`, `officials/service/visibility.py`, `name_masking.py`, `officials/models.py`; tests `access/tests/test_association_policy.py`.

**Interfaces / Consumes:** A8. **Produces:** presets ASSOCIATION_ADMIN {association.manage, people.manage, officials.read_unmasked}, ASSOCIATION_OFFICIALS {officials.manage, officials.read_unmasked}; action association.manage (ASSOCIATION); officials.manage/officials.read_unmasked gain ASSOCIATION scope (people.manage has it). `_association_rule`: Association→own pk (association.manage) or direct child (people.manage only); League→league.association==held; Club→club.association==held; Team→any team_club_ids club.association==held; Gameday/Gameinfo→owned league or participating member-club team. Officials consumers read the existing `Scopes.association_ids`.

- [ ] Failing tests: reach matrix (AFVD/AFVBy/DFFL/Munich Spatzen world) — association admin reads own dashboard, NOT child content; officials.read_unmasked reaches owned-league games; officials masking consumers honor Scopes.association_ids; `refuse_shared_people_manage` covers ASSOCIATION_ADMIN (D42); `ASSOCIATION_MANAGER` unchanged; one grants query.
- [ ] Run → FAIL → implement → PASS.
- [ ] Commit `feat(access): association presets, policy reach and Scopes`.

## Task A10: Delegation reach + R66 exception (Stack 3)

**Files:** Modify `access/policy.py` (_covers, _holds_preset, check_grant, check_revoke) and the matching revoke rule in `access/service/roles.py`; extend ADR 0031 + requirements matrix; tests `access/tests/test_association_delegation.py`.

**Interfaces / Consumes:** A9. **Produces:** association-scoped people.manage grantor may grant presets within reach WITHOUT holding each action (R66 exception, association grantors only); reach = own association and direct children (association presets, including `ASSOCIATION_MANAGER`, today system-admin only) + owned leagues (LEAGUE_ADMIN) + member clubs/teams (CLUB_MANAGER/TEAM_MANAGER/SCOREKEEPER/officials); ASSOCIATION_ADMIN appointed by sysadmin/parent/same-association admin; never self; association last-holder protection (exists, keep it); league/club/team grantors keep strict R66.

- [ ] Failing tests: AFVD appoints AFVBy admin + DFFL league admin; AFVD cannot appoint Munich Spatzen club manager (child's club); AFVBy can; league admin without club.manage still refused CLUB_MANAGER (strict R66); last association people.manage holder cannot be removed; self-grant refused; AFVD's admin grants and revokes ASSOCIATION_MANAGER at AFVD and AFVBy, while an unrelated association's admin, a grandparent's admin and a plain ASSOCIATION_MANAGER are refused; every grant/revoke audited.
- [ ] Run → FAIL → implement → PASS.
- [ ] Update ADR 0031 + role matrix (R32). Commit `feat(access): association delegation reach and R66 exception`.

## Task A11: Association roles UI + rollout + D38 (Stack 3)

**Files:** Modify `access/views/roles.py`, `service/roles.py`, `service/rollout.py`, `service/seed.py`, `service/requests.py`/`request_hub.py`; templates; tests `access/tests/test_association_roles.py`, `test_association_rollout.py`, `test_seed_d38.py`.

**Already done:** the roles page, its route, the scope-picker option and `roles.scope_of` (see "Already on `master`").

**Interfaces / Consumes:** A10; A13 before the D38 migration, unless this task makes the current officials list check the association. **Produces:** the page offers the new presets, and `ASSOCIATION_MANAGER` to an ASSOCIATION_ADMIN; platform area `associations` (PLATFORM_AREAS + sys LeagueRollout row); rollout_mode_for special-cases Association obj → ("sys","associations") without hiding the live page or blocking `ASSOCIATION_MANAGER` grants while off; audit links per branch pattern; seed SOURCE_PRESETS["association_account"]=ASSOCIATION_OFFICIALS + Proposal.association_id + CSV "association" column; audited migration of existing abbr-account grants; offd unchanged.

- [ ] Failing tests: new presets off/shadow/on; page and ASSOCIATION_MANAGER grants work while off; a migrated association account still sees its own officials list unmasked; grant/revoke via UI audited; association scope picker offers correct presets; D38 migration revokes platform coordinator + grants association ASSOCIATION_OFFICIALS with RoleAudit rows; offd keeps platform; shared account refused ASSOCIATION_ADMIN.
- [ ] Run → FAIL → implement → PASS.
- [ ] Commit `feat(access): association presets on the roles page, rollout area and D38 migration`.

## Task A12: Association edit & history pages (Stack 3)

**Files:** Create `teammanager/association_edit.py`, `association_history.py` + templates; modify urls; tests `teammanager/tests/test_association_edit.py`, `test_association_history.py`.

**Interfaces / Consumes:** A7, A11 (association.manage). **Produces:** `/association/<slug>/edit/` (association.manage; name/abbr/slug/logo/socials; parent sysadmin-only; audited via AssociationHistoryService); `/association/<slug>/history/` (association.manage, paginated). Dashboard edit/history buttons now shown for holders.

- [ ] Failing tests: edit refused without association.manage; parent change refused for non-sysadmin; every save audited; history paginated + gated; flat queries.
- [ ] Run → FAIL → implement → PASS.
- [ ] Commit `feat(teammanager): association edit and history pages`.

## Task A13: Association officials list v2 (Stack 4)

**Files:** Create/extend `officials/service/association_officials.py`; modify `officials/views.py`, `urls.py`, `teammanager/urls.py`; tests `officials/tests/test_association_officials_v2.py`.

**Interfaces / Consumes:** A5, A9. **Produces:** `/association/<slug>/officials/` registered ∪ deployed union; group-by league/club/flat toggle; license filter (default valid-only, "all" widens); league-admin scoping (rows restricted to actor's league teams unless association/platform reach); public masked; summary/search/CSV/course sign-ups kept; old `/officials/<abbr>/list/` + CSV redirect (301). Unmasking checks `officials.manage` against the association, not object-less. Lands before the D38 migration in A11, unless A11 fixes the current list.

- [ ] Failing tests: union includes deployed DFFL officials for AFVD; default valid-only; filter widens; league admin sees only own-league teams' officials; association admin sees all; an ASSOCIATION_OFFICIALS holder sees the own association unmasked and another one masked; masked names never leaked via search/filter; grouping correct; redirects resolve abbr→slug; CSV/courses preserved; flat queries.
- [ ] Run → FAIL → implement → PASS.
- [ ] Commit `feat(officials): association officials list v2`.

## Task A14: Feature docs + in-app help (Docs)

**Files:** Create `docs/topics/features/associations/overview.md`; update `gamedays/AGENTS.md`, `teammanager/AGENTS.md`, `officials/AGENTS.md`, access guide; index README links; in-app help topic + screenshot (add-help-topic skill).

- [ ] Write overview (model, hierarchy, ownership vs D39, dashboard, roles/delegation, officials list, rollout, D38 migration).
- [ ] Add help topic with screenshot per add-help-topic skill.
- [ ] Commit `docs: associations feature overview and help topic`.

---

## Issue mapping & dependencies

Epic (Feature): [#3548](https://github.com/dachrisch/leaguesphere/issues/3548) — Associations (Verbände). Children (Task): A1 [#3549], A2 [#3550], A3 [#3551], A4 [#3563], A5 [#3564], A6 [#3565], A7 [#3566], A8 [#3567], A9 [#3555], A10 [#3568], A11 [#3557], A12 [#3556], A13 [#3569], A14 [#3570] (all on `dachrisch/leaguesphere`).
- A1 → A2, A3, A4, A8
- A2 → A4
- A1 + A2 + A3 → A5
- A1 + A5 → A6
- A5 + A6 → A7
- A8 → A9 → A10 → A11
- A7 + A11 → A12
- A5 + A9 → A13
- A13 → the D38 migration in A11, unless A11 makes the current officials list check the association
- A7, A12, A13 → A14

Stacks land as separate PRs in dependency order; public dashboard (Stack 2) ships before the kernel (Stack 3); edit/history buttons appear only after A12.

## Execution handoff

Plan saved to `docs/superpowers/plans/2027-01-02-associations-plan.md`. Tracking epic: [#3548](https://github.com/dachrisch/leaguesphere/issues/3548); child issues A1–A14 are linked as sub-issues. Recommended execution: subagent-driven per task with a fresh reviewer gate (the kernel tasks A8–A11 are security-critical and benefit from independent review), or native inline if speed is preferred. Keep this file until A14 ships. Each GitHub issue carries its acceptance criteria; the per-issue TDD step detail is elaborated when the task is picked up.
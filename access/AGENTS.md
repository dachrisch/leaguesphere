# access/ — AGENTS.md

> Module guide. For repo-wide commands, testing setup, and deployment policy see the
> [root AGENTS.md](../AGENTS.md).

## Purpose

The **multi-tenant RBAC domain**: a tenant is a `League`; authorization is one
kernel, `can(action, obj, league)`, over stored `Grant` rows, presets and
derived roles. It replaces the `is_staff` ladder app by app, exposes the
`/access/` self-service pages and `/league-admin/`, and owns the rollout
switches, audit trail and league export.

Decisions and the requirements matrix live in
[ADR 0031](../docs/topics/architecture/adr/0031-rbac-grant-model.md) and the
RBAC plan docs under `docs/topics/planning/current/`. The policy kernel port
itself is `core/authz` (no models there); `access` registers into it at app
startup (`access/apps.py`).

## Role in the system

- `.importlinter` places `access` with the aggregator layer (same band as
  `home`, `teammanager`, `dbaccess`); it may import the domain apps and `core`,
  never `league_manager`. Every app can reach authorization through
  `core.authz`, not by importing `access`.
- **Two gates, deliberately different:** legacy code keeps deciding while a
  league/area rollout row is `off` (`AUTHZ_CONTEXT` global flag + per-league
  `LeagueRollout`). `shadow` compares and logs without changing outcomes;
  `on` lets the kernel decide. `legacy=True/False` passed to `decide()`/
  `holders_of()` says which side owns that call site.
- Derived roles are never stored: `REFEREE` comes from an acting Moodle
  official or `Official.user` (`AUTHZ_OFFICIAL_LINK`), `PLAYER` from
  `Person.user` (D11).

## Key files

- `actions.py` — the action catalogue (`_ACTIONS`), presets, scope types
  (`platform`, `league`, `club`, `team`, `association`), `ACTION_AREA` and
  `AREAS`. Changing a preset needs the requirements matrix and ADR 0031
  updated. `association:<id>` is a role scope for the association presets
  (`ASSOCIATION_ADMIN` = association.manage + people.manage +
  officials.read_unmasked; `ASSOCIATION_OFFICIALS` = officials.manage +
  officials.read_unmasked; `ASSOCIATION_MANAGER` = flagfun.manage) and
  association-grantable actions; `flagfun.register` is team-only for
  `TEAM_MANAGER`/`TEAM_ACCOUNT`, deliberately not `LEAGUE_ADMIN`. It is not a
  tenant or league-read filter: `_association_rule` reaches the own association
  and its owned leagues/member clubs/member-club teams (and games), while a
  direct child matches only `people.manage` for appointing its association
  presets. `people.manage`'s last holder cannot be removed. An
  association-scoped `people.manage` grantor (including `ASSOCIATION_ADMIN`)
  gets the **R66 exception**: presets within reach can be granted without
  holding every preset action (own/direct-child association presets, owned
  `LEAGUE_ADMIN`, member-club `CLUB_MANAGER`, member-team
  `TEAM_MANAGER`/`SCOREKEEPER`); league/club/team grantors keep strict R66,
  self-grants are refused and every change is audited. The association roles
  page `/access/people/association/<pk>/` stays live for Flag & Fun; the
  platform `associations` rollout area (sys row; `rollout_mode_for` maps an
  `Association` object to `("sys", "associations")`) gates only the new
  presets/`association.manage` while off/shadow. D38 migration
  `0015_associations_rollout_area.py` moves association accounts from platform
  `OFFICIALS_COORDINATOR` to their association's `ASSOCIATION_OFFICIALS`
  (audited, `offd` keeps platform); `seed_roles` proposes association accounts
  with a CSV `association` column.
- `policy.py` — the kernel: `grants_for(actor)` (one cached query per request),
  scope matching (`team_of`, `club_of`, `league_of`, association objects and
  `flagfun.manage` rows via `association_id`, officiating team, gameday
  signup), public reads, derived rights, completed-game and author rules.
- `predicates.py` — object/scope resolution helpers.
- `middleware.py` — `AuthzContextMiddleware`: builds the provisional actor and
  active league, sets/clears the `contextvars` scope in `finally`. Never
  authorizes DRF requests: `core.authz.drf` rebuilds the actor after DRF
  authentication (token requests may set `X-LeagueSphere-League`).
  `AUTHZ_CONTEXT` is inert by default (`"false"` in settings).
- `authentication.py` — `OfficialSessionAuthentication` for Moodle-only
  referees (no Django user, CSRF enforced).
- `shadow.py`, `audit.py` — shadow comparison and write auditing
  (`register_shadow`, `register_write_audit`).
- `models/` — `Grant` (+ `RoleAudit`), `AccessRequest`, `DenialAudit`,
  `Invitation`, `JoinLink`, `LeagueRollout` (+ `RolloutAudit`), `AuditEvent`.
- `migrations/` — `0014_association_presets.py` (association preset choices and
  constraints) and `0015_associations_rollout_area.py` (the `associations`
  platform rollout row and the audited D38 migration of association accounts
  from `OFFICIALS_COORDINATOR` to `ASSOCIATION_OFFICIALS`).
- `service/` — `roles.py` (who may grant/revoke what, managed scopes),
  `role_reach.py` (the `people.manage` reach helpers, re-exported by `roles.py`),
  `role_admin.py` (role index search/scope options), `role_queries.py`,
  `holders.py` (who must be notified, `holders_of` port), `requests.py`,
  `invitations.py`, `join.py`, `membership.py`, `rollout.py` (the
  `associations` platform area and `Association` object special case), `seed.py`
  (CSV-based day-one grants; association accounts propose
  `ASSOCIATION_OFFICIALS` with an `association` column), `identity_matching.py`,
  `export_league.py`.
- `views/` — `/access/my/`, `inbox/`, `people/…`, `invite/`, `join/`,
  `switch-league/`; `league_admin.py` is the tenant-filtered second admin site
  at `/league-admin/`. API: `GET /api/me/leagues/`, `/api/me/permissions/`.
- `management/commands/` — `seed_roles`, `set_rollout`, `check_rollout_rows`,
  `report_authz_disagreements`, `retire_team_accounts`, `export_league`,
  `expire_access_requests`, `audit_identity_links`, `purge_audit`.

## Conventions & gotchas

- **Grant writes have one API.** Use `Grant.objects.grant(...)` / `revoke(...)`
  so delegation (R66), self-grant refusal, last-`people.manage` protection and
  `RoleAudit` all run. `Grant.delete()` / `queryset.delete()` are refused;
  every save/bulk create/identity update/revoke/cascade writes an audit row.
  `bulk_create`/`update` share the same guards; do not bypass them.
- **Derived keys are non-null.** Scope/grant keys are materialised in columns
  because MariaDB allows duplicate NULLs in unique indexes; keep the PostgreSQL
  patterns out of this code.
- **Never leak `access` into `core` or gamedays.** Register policies through
  `core.authz` ports; domain services receive `legacy=` and call `decide()`.
- **Seed CSVs live outside the repo** (usernames are personal data). `seed_roles`
  is the only way the first `SYSTEM_ADMIN` rows exist; `user 1` is never
  proposed or seeded.
- **Rollout:** `area="all"` leaves `team-accounts` and platform `admin` alone;
  never switch `admin` on before its two system admins exist. `set_rollout` is
  the break-glass write path.
- **`/admin/` is the system admin's surface; `/league-admin/` is tenant-filtered**
  and gates the site on the `people` area while each model write follows its
  own action area.

## Testing

`pytest access/tests --ds=test_settings` (includes `access/tests/isolation/`).
Isolation tests are the contract: a tenant-scoped manager/queryset must never
return another league's rows, and cross-tenant detail answers 404. Every DB test
asserts its query count; keep the one-grant-query-per-request budget. New
action/preset changes require the matching catalogue, matrix and ADR updates.

# Associations (Verbände)

**Status:** Implemented (#3548)

Associations are the umbrella organisations above leagues and clubs
(`IFAF → AFVD → Landesverbände`). The feature gives them a profile and
hierarchy, league ownership, a public club-style dashboard, an officials list
that combines registered and deployed referees, and the `ASSOCIATION_ADMIN` /
`ASSOCIATION_OFFICIALS` presets on the existing `association:<id>` grant scope.

## Model and hierarchy

- `gamedays.models.Association` (`gamedays/models/association.py`): `abbr`
  (unique), `name`, unique `slug` (auto-generated when blank), `logo`,
  `homepage` / `facebook` / `instagram` / `youtube` (validated http/https URLs),
  `parent` (self FK, `PROTECT`, chosen only by a system admin) and
  `updated_at`. `clean()` refuses self-parents and cycles.
- `AssociationHistoryEntry`: append-only audit trail written only through
  `AssociationHistoryService.record(...)` (actions `created`, `updated`,
  `parent_changed`).
- `League.association` (`PROTECT`, nullable) records **ownership** (who runs
  the league); D39 participation (`association_league_ids`) is unchanged and
  remains a separate read filter. `League.association` is what the dashboard
  shows as owned leagues and what association officials are deployed in.
- `Club.association` records the member association.
  `Club.is_representative` flags a national/representative club (e.g.
  “Deutschland (AFVD)”) and its teams: they stay out of public club/team
  lists (club directory, venue map, omnisearch, DAL autocomplete, public
  aggregates) but appear on the association dashboard.
- `seed_associations` seeds IFAF/AFVD and the hierarchy from existing
  associations, maps leagues explicitly (DFFL* and AFVD Schul Flag Bowl → AFVD;
  pure state leagues → their Landesverband; ambiguous regional leagues stay
  `NULL`), supports `--dry-run` and prints an unassigned report. The `OHNE`
  placeholder stays parentless and is hidden from the public index and
  dashboard. **The hierarchy/league mapping needs owner confirmation before it
  is applied to a real environment** (German Landesverbände → AFVD → IAF/AFVD;
  LUX/SAFV/BAFL → IFAF; DFFL etc. as above).

## Public pages

- **Index** `/association/` (`association-list`): public card index with logo
  fallback, name, abbreviation and league/club/team counts; `OHNE` hidden.
- **Dashboard** `/association/<slug>/` (`association-detail`): public,
  server-rendered and query-flat. Shows the profile/social links, key figures
  (clubs, officials, players, gamedays), upcoming gamedays and the last
  completed gameday with results (drafts hidden), category table, child
  associations, owned leagues (teams/gamedays this season and next gameday),
  member-club cards (hidden when the association has no member clubs, e.g.
  AFVD), representative-team cards and officials licence cards. Officials names
  are masked unless the actor has `officials.read_unmasked` on the association
  (or is legacy staff / the association account); the officials link is shown
  only to those who may read the list. Holders of `association.manage` see
  **Bearbeiten** and **Verlauf** buttons.
- **Officials list v2** `/association/<slug>/officials/` (`association-officials`):
  the registered ∪ deployed union (officials registered to the association or
  its clubs/teams plus officials whose team plays in a current-season team of an
  owned league). Default is valid-licence-only; the filter widens to `all` or
  `unlicensed`. Group by league, club or flat, with summary, search,
  CSV download and course sign-ups kept. Platform and association reach see all
  rows; league-only actors see only their own leagues' teams; everyone else
  sees the public, masked list. Unmasking and contact data are decided against
  the association: `officials.manage` hides/shows contact data/courses/CSV,
  `officials.read_unmasked` shows names only; the legacy staff / association
  account rule still works. The old `/officials/<abbr>/list/` and
  `/officials/<abbr>/list/csv/` routes answer `301` to the slug URLs (unknown
  abbreviations are `404`).
- **Edit** `/association/<slug>/edit/` (`association-edit`): `association.manage`
  (plus legacy staff while the `associations` area is off). Edits name,
  abbreviation, slug, logo and social links; the `parent` field is offered and
  accepted only for system admins (`SYSTEM_ADMIN` or Django superuser), any
  other attempted parent change is refused with `403`. Every valid save writes
  an `AssociationHistoryEntry` (with field diffs and an audit note).
- **History** `/association/<slug>/history/` (`association-history`):
  `association.manage`, paginated 50 per page, query-flat, same access rule as
  edit.

## Roles, delegation and rollout

- Presets on the existing association scope (`association:<id>`):
  - `ASSOCIATION_ADMIN`: `association.manage`, `people.manage`,
    `officials.read_unmasked` — the association dashboard/profile, roles and
    unmasked names on its leagues/member clubs/teams.
  - `ASSOCIATION_OFFICIALS`: `officials.manage`, `officials.read_unmasked` —
    the association officials department.
  - `ASSOCIATION_MANAGER`: unchanged Flag & Fun `flagfun.manage`; distinct
    from `ASSOCIATION_ADMIN`.
- Association reach covers the own association's dashboard, owned leagues,
  member clubs and their teams/games; a parent reaches a **direct child's**
  association presets for delegation but never its leagues/clubs/teams.
- **R66 exception:** an association-scoped `people.manage` grantor (including
  `ASSOCIATION_ADMIN`) may grant presets within reach without holding each
  action of the preset: association presets on own/direct-child associations,
  `LEAGUE_ADMIN` on owned leagues, `CLUB_MANAGER` on member clubs,
  `TEAM_MANAGER`/`SCOREKEEPER` on member-club teams (current-season rule still
  applies). League, club and team grantors keep strict R66. Nobody grants to
  themselves; the last association `people.manage` holder cannot be removed;
  every grant/revoke is audited in `RoleAudit`.
- `/access/people/association/<pk>/` (`access-roles-association`) stays live
  for Flag & Fun. The new platform rollout area `associations`
  (`LeagueRollout` sys row, off/shadow/on) gates offering/accepting the new
  presets and `association.manage` action on the page: while off/shadow the
  page opens and `ASSOCIATION_MANAGER` grants keep working; with `on` the new
  presets and `association.manage` become available. `rollout_mode_for` maps
  an `Association` object to `("sys", "associations")`. The public dashboard
  needs no switch.
- **D38 migration** (`access/migrations/0015_associations_rollout_area.py`):
  existing association accounts (username = an association abbreviation) move
  from platform `OFFICIALS_COORDINATOR` to their own association's
  `ASSOCIATION_OFFICIALS`, audited (`RoleAudit` revoke + grant with source
  `seed_roles`, actor `SYSTEM`); `offd` keeps the platform coordinator.
  `seed_roles` proposes association accounts as `ASSOCIATION_OFFICIALS` with a
  CSV `association` column and `Proposal.association_id`; association accounts
  are shared accounts and never receive `people.manage`/`ASSOCIATION_ADMIN`
  (D42).

## Routes

| Route | Name | Purpose | Access |
| --- | --- | --- | --- |
| `/association/` | `association-list` | public association index | public |
| `/association/<slug>/` | `association-detail` | public association dashboard | public |
| `/association/<slug>/officials/` | `association-officials` | registered ∪ deployed officials | public; names/contact per grant |
| `/association/<slug>/officials/csv/` | `association-officials-csv` | CSV download | `officials.manage` on association / legacy |
| `/association/<slug>/edit/` | `association-edit` | profile edit | `association.manage` / legacy staff |
| `/association/<slug>/history/` | `association-history` | audit trail | `association.manage` / legacy staff |
| `/access/people/association/<pk>/` | `access-roles-association` | association roles | `people.manage` in reach |
| `/association/<abbr>/...` legacy | — | `/officials/<abbr>/list/` and CSV | 301 to slug URLs |

## Where the code lives

- Models/services/commands: `gamedays/models/association.py`,
  `gamedays/service/association_history_service.py`,
  `gamedays/service/association_metrics.py`,
  `roster/service/association_roster_metrics.py`,
  `officials/service/association_officials_metrics.py`,
  `gamedays/management/commands/seed_associations.py`.
- Public pages: `teammanager/association_index.py`,
  `teammanager/association_detail.py`, `teammanager/association_edit.py`,
  `teammanager/association_history.py`, templates `association_*.html`.
- Association officials list: `officials/service/association_officials.py`,
  `officials/views.py` (`OfficialAssociationListView`, legacy redirects),
  `officials/course_signup_views.py` (`OfficialAssociationCsvView`),
  `officials/templates/officials/association_list.html`.
- RBAC: `access/actions.py`, `access/policy.py`, `access/predicates.py`,
  `access/service/role_reach.py`, `access/service/role_queries.py`,
  `access/service/roles.py`, `access/service/rollout.py`,
  `access/service/seed.py`, `access/migrations/0014_association_presets.py`,
  `access/migrations/0015_associations_rollout_area.py`; ADR
  [0031](../../architecture/adr/0031-rbac-grant-model.md) and the RBAC
  requirements matrix.

## Tests

- `gamedays/tests/test_association_model.py`, `test_league_association.py`,
  `test_representative_club.py`, `test_seed_associations.py`,
  `test_association_metrics.py`.
- `teammanager/tests/test_association_index.py`,
  `test_association_detail.py`, `test_association_edit.py`,
  `test_association_history.py`.
- `officials/tests/test_association_officials_v2.py`,
  `test_association_officials_metrics.py`,
  `test_association_officials_consumers.py`,
  `test_association_course_column.py`, `test_association_csv.py`,
  `test_association_links.py`, `test_association_summary.py`.
- `access/tests/test_association_scope.py`,
  `test_association_policy.py`, `test_association_delegation.py`,
  `test_association_roles.py`, `test_association_rollout.py`,
  `test_seed_d38.py`.

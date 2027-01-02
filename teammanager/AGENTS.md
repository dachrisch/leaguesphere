# teammanager/ — AGENTS.md

> Module guide. For repo-wide commands, testing setup, and deployment policy see the [root AGENTS.md](../AGENTS.md).

## Purpose
The management UI for **teams, clubs, users, and player rosters** — CRUD screens for registering
teams, editing rosters, handling player transfers, and viewing achievements.

## Role in the system
A view/forms layer over domain models owned by [gamedays](../gamedays/AGENTS.md) — `teammanager`
has **no `models.py` of its own** and imports `gamedays.models` (`Team`, `Person`, etc.). It is the
primary human-facing entry point for team data that scheduling and scoring then consume.

## Key files
- `views.py` — the CRUD views (imports `gamedays.models`), including `ClubForm`
  and `ClubEditView` for the server-rendered club profile edit (`club_edit.html`):
  club `display_name`, venue coordinates (`venue_latitude`/`venue_longitude`,
  `venue_coordinate_override`; #3245) plus the `display_name` of the club's own
  teams and SG teams it participates in (foreign ids ignored; team/SG changes
  audited through `ClubHistoryService`, #3267).
- `club_index.py` — the public club index (`/club/`, `club-list`, #3471): renders the
  shared, cached club directory (`TeamRepositoryService.get_club_directory()`,
  24 h cache) with `team/all_teams_list.html`; the Team menu's "Übersicht" links here.
- `club_detail.py` — the public club profile (`/club/<slug>/`): profile, addresses,
  an OpenStreetMap embed card below the venue address when coordinates exist,
  computed metrics, the club's own and co-owned SG teams and officials grouped by
  team (names follow `officials.read_unmasked`, flat query count; SG rows carry the
  SG badge and member-club list, #3243; only currently valid licenses count as
  officials, and team headings link to `/officials/team/<pk>/list/`). Hosted
  gamedays use the structured `Gameday.venue` FK with the legacy free-text
  fallback (#3245). The dummy placeholder club and dummy teams are hidden.
- `team_dashboard.py` + `team_dashboard_data.py` — the public team dashboard (#3370)
  at `/club/<slug>/team/<pk>/list/season/<season>/`: header, live ticker, key
  figures, roster tabs (Spieler:innen, Sideline-Personal, Officials), upcoming
  and past gamedays and compact league standings. Public
  read with the roster guest masking rule; edit controls follow `roster.edit`.
  The header offers the team's `.ics` calendar subscription via
  `team_calendar_url`. The data helpers reuse the roster/officials/league-table
  services and keep one flat query count; the old `/roster/team/...` roster URLs
  redirect here.
  The **Flag & Fun** section (#3134) shows the team's active registrations
  (tournament, dates, International only — no contact/comment/additional rows)
  and a **Team anmelden** link only for actors holding `flagfun.register`.
- `club_history.py` — the club audit-trail page (`/club/<slug>/history/`): paginated
  append-only entries, decided on `club.manage` (club manager, league admin, or legacy staff while the area is off).
- `association_index.py` — public association index at `/association/` (`association-list`):
  cards with logo fallback, name, abbreviation and league/club/team counts; `OHNE` hidden.
- `association_detail.py` — public association dashboard at `/association/<slug>/`
  (`association-detail`, #3566): profile/socials, metrics, upcoming/last gameday,
  category table, child associations, owned leagues, member-club cards (hidden when
  empty), representative-team cards and officials licence cards; officials names and
  the officials link follow `officials.read_unmasked` on the association (legacy
  staff/association account included); edit/history buttons follow `association.manage`.
- `association_edit.py` + `association_history.py` — association profile edit
  (`/association/<slug>/edit/`, `association-edit`) and paginated history
  (`/association/<slug>/history/`, `association-history`) gated on
  `association.manage` (legacy staff while off). Parent changes require a system
  admin (`SYSTEM_ADMIN` or Django superuser); every valid save records an
  `AssociationHistoryEntry` with field diffs.
- `team_leave_rename.py` — server-rendered team leave-club + rename workflow (#3266):
  `team/<id>/leave-rename/` (club manager of the current club or SG member, or
  Liga-Admin), `team-leave/` list and `team-leave/<pk>/` detail/approve/reject
  (only Liga-Admin `team.manage` at league scope). Every GET/POST rechecks
  permissions server-side, rejects forged ids, renders validation errors and the
  per-official Moodle sync outcome (unlinked officials flagged).
- `club_referees.py` — the club-manager referee reassignment view
  (`/club/<slug>/referees/reassign/`, `club.manage` on the club, ownership of official
  and destination team rechecked server-side; SG seam lives in
  `officials.service.club_referees` for #3243).
- `overview.py` — the `/teammanager/` overview (`teammanager`): clubs and teams the
  actor manages or belongs to (league-admin leagues, club/team grants, team profile
  membership), grouped by league for league admins and by club otherwise, with a
  group-by switch, linked team names, per-row edit/move/history/roles actions,
  league-header dashboard/report links for the current season and a separate SG
  group; SG teams appear once. The header carries the **Flag & Fun** button
  linking to `/flagfun/`.
- `team_edit.py` — the standalone team edit page at
  `/club/<slug>/team/<pk>/edit/` (`team-edit`, `roster.edit`): only logo, display
  name, association, club and category are editable; name, description and location
  are read-only. The old `/teammanager/team/<id>`, `editteam`, `createuser`,
  `edituser`, `deleteuser`, `uploadplayers`, `deleteteam`, `addteam` and
  `playerdetail` pages were removed (roster players are edited on the public team
  dashboard/roster app; team creation stays at `/teammanager/team/new/`).
- `forms.py` — team/user/player forms.
- `urls.py` — routes below.

## Routes (`urls.py`)
Team overview: `/teammanager/` (`teammanager`).
Team creation for league managers: `/teammanager/team/new/` (`team-create`).
Team leave-club + rename workflow: `team/<id>/leave-rename/`, `team-leave/`,
`team-leave/status/<status>/`, `team-leave/<pk>/`.
Team edit: `/club/<slug>/team/<pk>/edit/` (`team-edit`, mounted from `league_manager/urls.py`).
Achievements admin: `achievements/`.
Public club index: `club/` (`club-list`, same root mount as the profile).
Public club profile: `club/<slug>/` (`club-detail`, mounted from the root URLconf in
`league_manager/urls.py`, not under `/teammanager/`); its history page is
`club/<slug>/history/` (`club-history`, same root mount), its profile edit page
`club/<slug>/edit/` (`club-edit`, `club.manage`; logo uploads under
`teammanager/club_logos`, every save audited through `ClubHistoryService`) and its
referee reassignment POST `club/<slug>/referees/reassign/` (`club-referee-reassign`,
`club.manage` on the club, audited through `ClubHistoryService`).
Team leave/rename workflow (#3266): `team/<id>/leave-rename/` (`team-leave-rename-create`),
`team-leave/` (`team-leave-rename-list`) and `team-leave/<pk>/` (`team-leave-rename-detail`).
Public association pages (root mount in `league_manager/urls.py`, not under
`/teammanager/`): `association/` (`association-list`), `association/<slug>/`
(`association-detail`), `association/<slug>/edit/` (`association-edit`),
`association/<slug>/history/` (`association-history`); its officials list
`association/<slug>/officials/` (`association-officials`) lives in `officials`.

## Conventions & gotchas
- **Do not add domain models here** — teams/persons are defined in gamedays; add fields there.
- `uploadplayers/` does bulk roster import; validate against gamedays' `Team` relationships.
- Player eligibility rules for gamedays are enforced in [passcheck](../passcheck/AGENTS.md), not here.

## Tests
```bash
cd leaguesphere && pytest teammanager
```


## CI scope (scoped CI)

Changes here run: **python-officials shard scope (includes `teammanager/` tests).** Scoping details: [Scoped CI](../docs/topics/deployment/scoped-ci.md).

## i18n

- Backend catalog: `locale/<language>/LC_MESSAGES/django.po`. German stays the source
  language and English is filled alongside.
- Update catalogs with `python3 scripts/update_i18n_catalogs.py --app <app>`, never with
  `makemessages` by hand. Conventions:
  [ADR 0033](../docs/topics/architecture/adr/0033-i18n-catalog-keys.md).

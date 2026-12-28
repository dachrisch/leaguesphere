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
  The data helpers reuse the roster/officials/league-table services and keep
  one flat query count; the old `/roster/team/...` roster URLs redirect here.
- `club_history.py` — the club audit-trail page (`/club/<slug>/history/`): paginated
  append-only entries, decided on `club.manage` (club manager, league admin, or legacy staff while the area is off).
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
- `forms.py` — team/user/player forms.
- `urls.py` — routes below.

## Routes (`urls.py`)
Team CRUD: `addteam/`, `team/<id>`, `editteam/<id>`, `deleteteam/<id>`
(POST only; a team with games is kept and the page says why).
User CRUD: `createuser/<team_id>`, `edituser/<user_id>`, `deleteuser/<user_id>`.
Players: `playerdetail/<player_id>`, `uploadplayers/<team_id>` (bulk upload), `achievements/`.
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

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
  and `ClubEditView` for the server-rendered club profile edit (`club_edit.html`).
- `club_detail.py` — the public club profile (`/club/<slug>/`): profile, addresses,
  computed metrics and the club's teams, with a flat query count.
- `club_history.py` — the club audit-trail page (`/club/<slug>/history/`): paginated
  append-only entries, decided on `club.manage` (club manager, league admin, or legacy staff while the area is off).
- `forms.py` — team/user/player forms.
- `urls.py` — routes below.

## Routes (`urls.py`)
Team CRUD: `addteam/`, `team/<id>`, `editteam/<id>`, `deleteteam/<id>`.
User CRUD: `createuser/<team_id>`, `edituser/<user_id>`, `deleteuser/<user_id>`.
Players: `playerdetail/<player_id>`, `uploadplayers/<team_id>` (bulk upload), `achievements/`.
Public club profile: `club/<slug>/` (`club-detail`, mounted from the root URLconf in
`league_manager/urls.py`, not under `/teammanager/`); its history page is
`club/<slug>/history/` (`club-history`, same root mount) and its profile edit page
`club/<slug>/edit/` (`club-edit`, `club.manage`; logo uploads under
`teammanager/club_logos`, every save audited through `ClubHistoryService`).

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

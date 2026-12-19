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
- `views.py` — the CRUD views (imports `gamedays.models`).
- `forms.py` — team/user/player forms.
- `urls.py` — routes below.

## Routes (`urls.py`)
Team CRUD: `addteam/`, `team/<id>`, `editteam/<id>`, `deleteteam/<id>`.
User CRUD: `createuser/<team_id>`, `edituser/<user_id>`, `deleteuser/<user_id>`.
Players: `playerdetail/<player_id>`, `uploadplayers/<team_id>` (bulk upload), `achievements/`.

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

- This app's backend catalog (`locale/<language>/LC_MESSAGES/django.po`) lands with its
  i18n PR; until then the German source text is the fallback. German stays the source
  language and English is filled alongside.
- Update catalogs with `python3 scripts/update_i18n_catalogs.py --app <app>`, never with
  `makemessages` by hand. Conventions:
  [ADR 0033](../docs/topics/architecture/adr/0033-i18n-catalog-keys.md).

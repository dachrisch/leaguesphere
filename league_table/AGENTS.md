# league_table/ — AGENTS.md

> Module guide. For repo-wide commands, testing setup, and deployment policy see the [root AGENTS.md](../AGENTS.md).

## Purpose
Computes and serves **league standings** — points, wins/losses, and tie-breakers — for both
group-phase and overall-league formats.

## Role in the system
A read/compute layer over game results owned by [gamedays](../gamedays/AGENTS.md). It defines the
ranking rules (rulesets, tie-break steps, point adjustments) and produces the tables shown in the
web UI and exposed for export.

## Key models (`models.py`)
`LeagueGroup`, `LeagueRuleset`, `TieBreakStep`, `LeagueRulesetTieBreak`, `LeagueSeasonConfig`,
`OverrideOfficialGamedaySetting`, `TeamPointAdjustments`.

`LeagueSeasonConfig` is `unique_together`-constrained on `(league, season)` — at most one row per
league+season, since [officials](../officials/AGENTS.md)'s
`officials_compliance_service.py` and `signup_service.py` both resolve config by that pair alone
and assume a single match. `allow_teams_to_apply` (#3251) opts a league+season into team
applications on gamedays; the per-gameday override lives on `Gameday` in gamedays.

`LeagueSeasonConfig`'s `check_officials_automatically`/`min_officials_*` fields (and its
`exclude_gamedays` M2M, reused as the exclusion list for this check too) are read by
[officials](../officials/AGENTS.md)'s `officials_compliance_service.py`, itself consumed by
[matchreport](../matchreport/AGENTS.md) — a cross-app dependency to keep in mind when changing
this model's shape. Its `transfer_ban_gamedays*` and `transfer_deadline` fields are read by
[roster](../roster/AGENTS.md)'s ban and Wechselschluss services, not here, and
`show_player_names_in_liveticker` is read by [liveticker](../liveticker/AGENTS.md) (F7, GDPR:
default off; only an active opt-in lets the public ticker show a player's last name).

## Service layer (`service/`)
Standings logic is centralized here so the web UI and exports stay consistent — **change ranking
behavior here, not in views:**
- `league_table.py`, `league_table_service.py` — table assembly. Historical team names (#3266) are resolved at the season's last gameday (`team__description`), current-season rows carry `team__formerly` and `team__search_text`; ranking stays keyed by `team_id`.
- `ranking/` — ranking + tie-break resolution.
- `leaguetable_repository.py` — data access; `datatypes.py` — value types;
  `leaguetable_settings.py` — configuration.

## Routes (`urls.py`)
- `<str:league>/<str:season>/` — standings for a league+season.
- `<str:league>/` — league overview.

## Conventions & gotchas
- Tie-break ordering is data-driven (`TieBreakStep` / `LeagueRulesetTieBreak`); extend the ruleset
  models rather than hard-coding comparison logic.
- A `LeagueSeasonConfig` without a ruleset is ranked by the shared default
  (`LeagueRuleset.shared_default()`, seeded by migration 0011): read `effective_ruleset()`, not `ruleset`.
- An empty `leagues_for_league_points` means the config's own league: read
  `league_points_league_ids()`, not the relation. Without a config there is no table; the page then
  tells whoever holds `league.configure` what is missing and links to the form.
- `TeamPointAdjustments` applies manual point corrections — factor it in for any new aggregation.

## Tests
```bash
cd leaguesphere && pytest league_table
```


## CI scope (scoped CI)

Changes here run: **python-gamedays (pytest gamedays/ league_table/) — coupled with gamedays.** Scoping details: [Scoped CI](../docs/topics/deployment/scoped-ci.md).

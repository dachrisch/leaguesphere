# Roster management

Player rosters belonged to "the current calendar year" until this feature: a
roster row was visible if its `joined_on`/`left_on` year matched the year in the
URL. Seasons are the unit the league actually organizes by, so the roster now
belongs to a **season**, and starting a new season is a guided step instead of
23 manual entries.

Related: [Season rollover](../season-rollover/overview.md) creates the season and
its league/team assignments; this feature fills that season's roster.

## What a team sees

`/passcheck/team/<pk>/list/` — the roster of the team's **current season**.

- A **season selector** replaces the old year filter. It lists every season the
  team appears in (`SeasonLeagueTeam`), newest first — newest is by `slug`, the
  only season ordering the codebase has (`gamedays/service/season.py`).
- A team with **no season at all** keeps the old behaviour: the current calendar
  year, rendered without a selector. Old data never disappears.
- An **empty** season that has something to carry over shows a banner linking to
  the carry-over wizard.
- Every row keeps its history link (`player/<pk>/history/`).

| Route | Purpose |
|---|---|
| `/passcheck/team/<pk>/list/` | Roster of the team's current season |
| `/passcheck/team/<pk>/list/season/<season_id>/` | Roster of one explicit season |
| `/passcheck/team/<pk>/season/<season_id>/carryover/` | The carry-over wizard |
| `/passcheck/team/<pk>/list/<year>/` | **Legacy**: redirects onto the season route |

The legacy year URL resolves the year to a season by `slug` (`2026` →
`season.slug == "2026"`). An unknown year falls back to the team's current
season, and a team without any season goes to the plain roster URL: a valid team
never 404s there.

## Carry-over wizard

`SeasonCarryoverService` (`passcheck/service/season_carryover_service.py`):

- **Source** = the team's latest prior season (greatest `slug` below the
  target's).
- **Preview** = every player active in the source season (`left_on is None`),
  **preselected**. A player who already has a row in the target season is shown
  unchecked with the note "Bereits in dieser Saison".
- **Apply** creates one target row per selected player, copying the jersey
  number, with `joined_on` = the POST date, `left_on = NULL` and
  `left_reason = ""`. It is **idempotent**: re-applying creates nothing and
  reports the rows as already present.
- A jersey number used twice among the selected players (or already held by an
  active row of the target season) is **reported, never renumbered**: the first
  player by `(last_name, first_name, pk)` is carried over, the rest are listed
  in the summary with their number. A team decides its own numbers.
- Every created row appends one `season_carried_over` history entry naming the
  source season.
- The whole apply runs in `transaction.atomic()`; writes are **one bulk
  statement per table**, so the cost does not grow with the number of players
  (8 queries for any selection that creates rows: 3 to read, insert, re-read,
  history insert, plus the savepoint pair).

The result is reported in German on the target season's roster, e.g.
"2 Spieler aus der Saison Saison 2025 übernommen. 1 waren bereits in dieser
Saison." or "1 wegen doppelter Trikotnummer nicht übernommen (#9 Carla Claus)".

## Leaving is still not deleting

"Delete" was replaced by **leave** (Phase 1): `left_on` + `left_reason` are set,
the row and its gameday history stay, and `player/<pk>/reactivate/` clears the
leave again. The legacy `player/<pk>/delete/` URL only redirects to the leave
page. A carried-over row is a **new** row: the previous season keeps its own
rows, its jersey numbers and its statistics.

## Data model

`Playerlist.season` (`ForeignKey` to `gamedays.Season`, `PROTECT`, nullable,
`related_name="roster_entries"`).

- Migration `0011` adds the column, `0012` backfills it reversibly: a row joins
  the season whose slug or name contains its `joined_on` year (a whole-number
  match, so "Saison 12026" does not capture 2026); a tie goes to the greatest
  slug; no match leaves `NULL`.
- `NULL` is permanent, not a transitional state: such rows are the **legacy
  fallback** and still appear on a season whose slug is a plain four-digit year
  equal to the row's `joined_on` year.
- The backfill writes one `UPDATE` per matched season, not per row.

## Permissions

The roster page is public (pass numbers stay hidden from anonymous visitors).
The carry-over wizard requires `roster.edit` at team scope via
`roster_authz.roster_team_edit_allowed` — one `core.authz.decide` call whose
legacy thunk is today's `PermissionHelper.has_staff_or_user_permission`, so a
team account may carry over its own roster and staff may carry over any team's.
An outsider gets a 403 and nothing is written.

## Not in this feature

Transfers (their own phases), bans, sideline roles, the pass-number approval
workflow and the import pipeline. The transfer flow still moves a single
`Playerlist` row and ignores seasons.

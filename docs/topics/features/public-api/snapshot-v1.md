# `GET /api/snapshot/`: contract, schema version 1

Machine-readable: `/openapi.json`, described in
`gamedays/api/snapshot_schema.py`. A payload change must update that file;
`test_snapshot_schema.py` fails otherwise.

Implementation: `gamedays/api/snapshot.py`. Tests:
`gamedays/api/tests/test_snapshot.py`, `test_snapshot_public_api.py`,
`test_snapshot_schema.py`,
`league_manager/tests/test_cors.py`.

## Access

- Anonymous; no authentication, no API key.
- CORS: `Access-Control-Allow-Origin: *` on this path only; methods
  GET/HEAD/OPTIONS; request header `If-None-Match` allowed; `ETag` and
  `Retry-After` exposed; never credentialed.
- Rate limits: the general anonymous rate (120/min per IP) for every request.
  Dump-sized scopes (no team/league/season/date/status filter, more than 100
  gamedays, or `include=standings` which fans out to full table computes)
  additionally cost the strict 60/hour per-IP rate, but only when the payload
  has to be rebuilt. Narrow scopes are bounded per scope (30 s rebuild floor)
  plus a looser 600/hour per-IP rebuild rate.
  A `429` carries `Retry-After`.

## Licence

The data is licensed under
[CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). Logos, the
LeagueSphere brand and personal data are excluded. The published text is
`league_manager/templates/data-license.txt` (`/data-license.txt`); the id, URL
and credit line are constants in `league_manager/constants.py`.

## Scope parameters

A repeated parameter is OR, different parameters are AND.

| Parameter | Meaning |
|---|---|
| `team=<id>` | Gamedays in which the team has a result row (includes unplayed fixtures). |
| `league=<id>` | Gamedays of the league. |
| `season=<id>` | Gamedays of the season. |
| `year=YYYY` | Seasons whose name starts with the year (`2025` → `2025`, `2025/2026`). Merged into `season`. A well-formed year without a matching season gives an empty scope. |
| `date_from`, `date_to` | `YYYY-MM-DD`, inclusive, on the gameday date. |
| `status` | Gameday status (`DRAFT`, `PUBLISHED`, `IN_PROGRESS`, `COMPLETED`). Drafts are never served: `DRAFT` is accepted but matches nothing. |

Unknown ids, malformed dates/years and unknown statuses return `400` with a
message per parameter. Unknown parameter *names* are ignored (cache-busters
rely on it), so a typo such as `?leage=7` returns the unfiltered scope; clients
can check the echoed `scope`.

## Includes (`include=a,b,…`)

All opt-in; without `include` the payload carries gameday entries only.

| Token | Adds |
|---|---|
| `games` | `gamedays[].games[]`: id, gameday, scheduled, field, officials (id of the officiating team), stage, standing, status, `results[]` (`team_id`, `team_name` short code or placeholder label — the short name valid on the gameday date (#3266), `fh`, `sh`, `pa`, `isHome`), `halftime_score`, `final_score`. |
| `logs` | `games[].log`: the full event log, same shape as the game log page. It carries `inPossession` (team name or `null`) and `events[]`: every raw row, newest first, including the penalties, timeouts, first downs and time the per-half `entries` omit. Every `events[]` row has `id`, `sequence`, `seq` (event-store sequence, `null` for rows it did not write), `payload` (reserved, currently always `null` here), `team` (name or `null`), `event`, `player`, `input`, `half`, `cop`, `isDeleted` and `time` (UTC ISO-8601 on the gameday's date). The per-half `entries` keep their `sequence` and `time`, plus `isDeleted` when corrected; `cop` entries also carry `player` (jersey number or `null`). |
| `teams` | Top-level `teams: {"<id>": {name, description, logo, club, club_name, category, display_name, display_badge, display_suffix, former_names}}` for every team in scope (result teams plus `team` filter). `description` is the full name; `logo` is an absolute URL or `null` (a team logo falls back to its club logo; an SG never falls back); `club` is the club id or `null`; `club_name` follows the club brand hierarchy (`Club.display_name` then `Club.name`, falling back to `description` while a team has no club/SG); `category` is the raw badge value (`""` when unset). Additive fan display fields (#3267): `display_name` is the resolved base (`Team.display_name` → `Club.display_name` → `Club.name`, or the team description for an SG/clubless team), `display_badge` is the raw category whose badge disambiguates the team (or the club team's normal category badge), and `display_suffix` is a stable Roman suffix derived from the team id when two teams still collide (every colliding peer carries one). All three are deliberately language-neutral, because the cached payload has no language in its key; clients translate the raw category themselves. Additive former-name history (#3266): `former_names` is a chronological list of `{description, name, display_name, valid_from, valid_until}` objects; `valid_from` is inclusive or `null` for the earliest recorded name, `valid_until` is the exclusive end (the rename's effective date). Existing teams without history rows serve `[]`. |
| `standings` | Top-level `standings[]`: one entry per league-season in scope that has a table (`league {id, slug, name}`, `season {id, slug, name}`, `ranking` = tie-break step keys in order, `rows[]` with `rank` (within group), `group`, `standing`, `team_id`, `team__description`, `team__formerly`, `wins`, `draws`, `losses`, `games_played`, `pf`, `pa`, `diff`, `win_points`, `win_quotient`). `team__description` is the team name valid at the season's last gameday (#3266); `team__formerly` is the former-name hint on a current-season table and `""` on historical seasons. Covers the whole league-season, not just the scope's teams. Cups/tournaments have no table. |
| `live` | Implies `games`. Today's games that are not `beendet` get `live {status, time, home {name, score, isInPossession}, away {…}, ticks[] {text, type, value, team, time}}` (latest 5 ticks, same text as the liveticker). Tick text contains a player's last name next to the jersey number where the league season enabled `show_player_names_in_liveticker`; everywhere else in the snapshot players are jersey numbers only. |

`logs[].time` is the stored UTC time-of-day recombined with the gameday's
date, not the response date, so historical snapshots stay correct.
Entries that share a sequence (a touchdown and its conversion) share one
`time`; the raw `events[]` rows keep their own times.

`logs[].events[]` is ordered newest first by insertion id, not by
`created_time`'s time-of-day: a 23:59 row must not sort before the 00:05 row
entered after midnight. A touchdown and its conversion stay adjacent, and
`events[].input` is `null` (never an empty string) when the event has no
detail.

## Envelope

```json
{
  "schema_version": 1,
  "generated_at": "2026-10-04T12:00:00+00:00",
  "etag": "…",
  "scope": {"league": null, "season": [9], "team": [159], "date_from": null,
            "date_to": null, "status": null, "include": ["games", "teams"], "count": 8},
  "gamedays": [{"id": …, "name": …, "season": 9, "season_display": "2026",
                "league": 7, "league_display": "…", "date": "2026-05-09", …}],
  "teams": {…},
  "standings": […]
}
```

Gameday entries also carry `author` and `has_designer_state`; they are not part
of the contract and may be dropped in a later schema version.

## Freshness

- Every response has an `ETag`; `If-None-Match` returns `304` when nothing in
  the response changed: gamedays, games, results, logs, plus team and club
  edits including `display_name` changes (`teams`), former-name history edits
  (`teams`, `name_history.updated_at`), every result and point adjustment of the league-season
  (`standings`) and the current date (`live`).
- Payloads are cached for 300 s per ETag. While a gameday runs, a scope is
  rebuilt at most every 30 s; requests in between get the latest build under
  its own ETag.
- Polite clients poll at most once a minute, only while games are live, and
  pause when nobody is looking.

## Versioning

`schema_version` 1 changes additively only: new fields, new includes, new
filters. A breaking change ships as a new version side by side with v1.

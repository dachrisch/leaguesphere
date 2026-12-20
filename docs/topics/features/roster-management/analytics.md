# Roster management analytics on the Journey Dashboard

**Status:** Implemented

The Global Journey Dashboard (`/journeys/dashboard/`) shows how teams use roster
management and how prepared they are for gamedays. It is gated by
`analytics.read` (staff while the platform switch is off), like the other
dashboard sections. The data is read from the existing roster tables at request
time: no new roster schema, no new events and no dual-write are involved.

## Endpoint

`GET /api/journey/roster-management-stats/` accepts:

| Parameter | Meaning | Default |
| --- | --- | --- |
| `days` | comma-separated subset of `7,30,90` | `30` |
| `league` | league id or exact (case-insensitive) name | all registered leagues |
| `season` | season name, numeric id or name fragment | current calendar year |

An invalid `days` value returns `400` with a `days` error. A season that cannot
be resolved returns a zero-filled payload with `"season": null`. The response
carries an `ETag` over the computed payload; conditional requests get `304`.
The payload is hash-based because the roster tables have no `updated_at` column.

### Response shape

- `windows.<days>.adoption`: active teams, roster changes, decided
  transfers/requests with approval rates, bans, season carry-overs and imports.
- `windows.<days>.transfers`: pending/approved/rejected, decided, approval rate
  and median `approval_date - created_at`.
- `windows.<days>.requests`: the same funnel for `PassNumberChangeRequest`, split
  by kind (`pass_number`, `jersey_number`, `markers`).
- `windows.<days>.bans`: created, active, lifted and bans linked to an approved
  transfer.
- `windows.<days>.sideline`: selected `SidelinePresence` rows, gamedays with a
  sideline selection, gamedays with a `PasscheckVerification` and their ratio.
- `windows.<days>.by_league`: the same metrics per registered league.
- `readiness`: registered teams (`SeasonLeagueTeam.teams`), teams with at least
  one active player row, active player/sideline rows, participating teams
  (`Gameresult` in the season) and the share of those with a `PlayerlistGameday`
  selection. Readiness is not windowed, and every player/sideline count is
  restricted to registered teams.

Active teams are teams with roster activity in the window, including transfer,
request and ban rows. Carry-overs and imports count distinct local days of a
history action, so one wizard run is not inflated per player row. All windows
are computed from one bounded fetch, keeping the query count flat as data grows.

`player_coverage_rate` is registered teams with at least one active player row
over all registered teams, so it can never exceed 100%; active rows of teams
that are not registered in the season do not count towards the numerator.

### Accepted v1 omissions

- **Page opens (`roster_opened`)** are not reported. These metrics are derived
  from stored rows, and the roster UI emits no open event, so there is nothing
  honest to count. A follow-up can add one once the UI tracks opens.
- **The adoption card** at `/api/journey/events/adoption/` does not repeat the
  roster metrics. The dedicated Roster Management section on the same dashboard
  already renders them in full, and the adoption endpoint stays a cheap
  per-feature count; adding the roster build there would run twelve extra
  queries for a duplicate card.

## Dashboard section

`journey_dashboard/src/components/RosterManagementMetrics.tsx` renders the
section with 7/30/90-day tabs, season readiness, adoption and workflow cards,
an empty state and a per-league table. Copy is translated (`ui:rosterManagement.*`)
in both locales. Only aggregates and internal ids are shown: history notes,
player names and pass numbers never reach the browser.

The session view (`/api/journey/journeys/sessions/`) also merges
`PlayerHistoryEntry` rows into user sessions as `roster_<action>` events in the
`roster` category. Their metadata is limited to internal `team_id`, `season_id`
and `player_id`. Roster rows without an actor are not attributed to a user;
actions outside an existing journey are grouped into a synthetic session per
user and local day.

## In-app help

Staff-facing help: [`/help/journey-analytics/`](https://leaguesphere.app/help/journey-analytics/),
linked from the [roster help topic](https://leaguesphere.app/help/roster/).

# League dashboard: design

> **Status:** completed — archived 2026-12-30.

Approved 2026-12-22 from interactive mockups (desktop, mobile, special cases).

## Intent
Picking a league shows only a list of gamedays today. Fans and teams should see
the whole league at once: who plays next, where everybody stands, who leads the
statistics and what already happened. It must work well on phones.

## Non-goals
- No new statistics beyond those listed here, no progress bars, no venue or
  "biggest win" tiles.
- No React app, no new public API, no schema migration.
- The full standings page stays as it is.

## Approaches
- Django templates with Bootstrap 5 (chosen): same stack as the replaced page,
  fast on phones, easy to split per tile.
- A new React app over a JSON API: more interactive, but a new build, a new API
  and no benefit for read-only tiles.

## Pages
- `/gamedays/<year>/<league>/` becomes the dashboard. `/gamedays/`,
  `/gamedays/<year>/` keep the list, restyled as compact rows.
- `/gamedays/<year>/<league>/statistics` is rebuilt, front and back end.
- Both new pages use the full page width (`container-fluid`).

## Season
A "season" is the calendar year of the gameday date, for dashboard and
statistics alike. The season drop-down lists the years with visible gamedays of
the league. If the current year has none, the league page redirects to the latest
year that has. League config and standings come from the `Season` of those
gamedays (fallback: the season named like the year).

## Dashboard, in order
Desktop: header; upcoming (2/3) beside "Season so far" (1/3); standings (2/3)
beside teams (1/3); team statistics; player statistics; past gamedays in three
columns. Phone: header, upcoming, standings, team statistics, player statistics,
past gamedays, season so far, teams.

- **Header:** league name, first to last gameday date (`–` if none), number of
  teams and gamedays, league drop-down (the leagues with visible gamedays in the
  selected year, plus "show all") and season drop-down.
- **Upcoming / live:** on a gameday the live tile takes this place: ticker
  status, running scores and a ticker link. Without upcoming gamedays, a note.
- **Season so far:** "gamedays played X / Y" and "games finished A / B",
  excluding finals and relegation.
- **Standings:** narrow table (rank, team, GP, W, L, diff, quotient; phones drop
  GP and quotient), Bootstrap tabs per group, link to the full table. Hidden
  without a table. Teams without a finished game are not ranked here (they stay
  in the teams tile), so the tile is hidden before the first finished game.
- **Teams:** the league's teams with logo or initials; taken from the games when
  no teams are assigned, without schedule placeholders.
- **Team statistics:** top 3 points scored, interceptions, fewest points allowed.
- **Player statistics:** top 3 scorers, top 3 interceptions.
- **Past gamedays:** latest three, "show all N".
- Statistic blocks link to the statistics page. Desktop shows the lists side by
  side; narrow screens show Bootstrap `nav-tabs`.

## Statistics rules
- Finals and relegation gamedays (name contains "Final" or "Relegation") are left
  out, as today.
- Teams rank per game played (total shown small); players rank by totals only.
- Team points scored and allowed come from finished game results, so they match
  the standings. The old page counted logged events, so numbers can differ.
- Team event counts (TD, extra points, interceptions, safeties) use finished
  games only, like the games they are divided by. Player totals count all logs,
  including running games.
- When one year spans several `Season` records, each season's setting decides
  whether its players are named. If the settings differ, a player appears once
  by name and once by jersey number.
- Player names appear only when the league setting allows it, else jersey numbers.
  A named player is one row whatever jersey number was worn; players who share a
  name stay separate rows.
- The dashboard lists are cut at three rows, even when a tie crosses third place
  (the name decides).
- Team names are the historical names of that season, as in the standings.
  Accepted limitation: when one year spans several `Season` records, every name
  resolves at the latest visible gameday's season (the one the standings use), so
  an earlier season of the same year can show a later name. A per-season split
  would show one team under two names in one year.

## Statistics page
Season drop-down and back link; Bootstrap tabs Players / Teams. Players: tabs
Points, Touchdowns, Extra points, Interceptions, Safeties. Teams: games, points,
per game, TD, 1-XP, 2-XP, interceptions, safeties, points allowed (phones show
points, interceptions, allowed). One calculation serves dashboard and page.

## Constraints
Draft gamedays stay hidden exactly as today. German and English. Query counts do
not grow with the number of gamedays or teams. `gamedays` reaches other apps only
through its hook modules.

One exception: the live scores come from the liveticker feed, which costs about
three queries per gameday that is live right now. It is bounded by one league and
one day.

## Left to the builder
Exact markup and CSS within the mockups, wording of empty states, cache use.

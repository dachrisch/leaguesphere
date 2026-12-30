# Match report sheets: Spielberichtsbogen and Spieltagsbericht (design)

**Status:** approved 2026-12-12. Plan: [2026-12-12-match-report-sheets-plan.md](./2026-12-12-match-report-sheets-plan.md).
**Mockup:** [Spielbericht sheets draft](https://claude.ai/artifact/PtUnSMQm6jyQmSStHH4V73) (private, sample data).
**Reference:** [AFVD Spielberichtsbogen](https://afvd.de/wp-content/uploads/2025/08/AFVD_SPIELBERICHTSBOGEN.pdf).
**Rules check:** [gap analysis against Flag-BSO 2026](./2026-12-13-match-report-bso-gap-analysis.md).

## Intent

Today "Spielberichtsbogen Lite" is one long accordion page per gameday
(`matchreport/templates/matchreport/gameday_detail.html`). It becomes:

- a **Spieltagsbericht** page summarising the gameday,
- a **Spielberichtsbogen** sub page for every game, modelled on the AFVD sheet,
- A4 print views of both, saved as PDF from the browser.

## Goals

- Show on the new pages everything the current page shows.
- Fill the game sheet with the data LeagueSphere already has.
- One action produces the whole gameday as one PDF: gameday sheet, then every game sheet.

## Non-goals

- No new data collection, models or migrations.
- No server-side PDF generation.
- No data for coaches, medical staff or cheerleaders (AFVD page 2) or for the "A" column.
  Since 2026-12-13 the sheet has empty fields for coaches and the "A" column, to fill in by hand.
  **Update 2026-12-16:** the "A" column's A/2/J markers are planned as Phase 11 of the
  [roster management plan](../current/2026-12-01-roster-management-plan.md) ([#3035](https://github.com/dachrisch/leaguesphere/issues/3035));
  the hand-filled column remains until that phase lands.
- The gameday list, the referee CSV export and the officials team list do not change.

## Anti-goals

- A sheet that shows someone more than the current page would.
- A print view that drops rows or columns without saying so.

## Approaches

| Option | Trade-off |
|---|---|
| **A. Browser print** (chosen) | No dependencies. One extra click; page breaks may differ slightly between browsers. |
| B. WeasyPrint | Real download, same templates, but system packages in the production image and CI. |
| C. fpdf2 | Real download without system packages, but a second layout in Python. |

A was chosen on 2026-12-12 because PDF should be added only if it is easy. B can
later reuse the same print templates.

## Pages

| Route (under `/matchreport/`) | Page |
|---|---|
| `gameday/<pk>/` | Spieltagsbericht (replaces today's detail page, same URL name) |
| `gameday/<pk>/game/<gameinfo_pk>/` | Spielberichtsbogen for one game |
| `gameday/<pk>/print/` | print: gameday sheet |
| `gameday/<pk>/print/?games=all` | print: gameday sheet and all game sheets |
| `gameday/<pk>/game/<gameinfo_pk>/print/` | print: one game sheet |

Server-rendered Django templates in LeagueSphere's Bootstrap style; German copy.

### Spieltagsbericht

1. Header: league, date, gameday name, start, venue (maps link), number of games.
2. Spiele und Ergebnisse: time, field, home, score, away, status, officiating team,
   officials warning. A row opens the game sheet.
3. Teams und Passcheck: roster size per team, and every passcheck entry (time with
   date, official, account, team, note). A team opens its player list (number, name,
   pass number, birth year, sex). Passcheck CSV download.
4. Offizielle: name, licence, licence number, games officiated.
5. Regelverstöße: the officials check result per game, as today, including the
   line that says why a gameday was not checked. Violations belong to a game, not
   to a person.
6. Vorkommnisse: game notes and penalty count per team.

The print view adds signature lines for the Spieltagsleitung and place/date.

### Spielberichtsbogen

| Field | Source |
|---|---|
| Liga, Datum, Spielort | `Gameday.league`, `.date`, `.address` |
| Feld, Kick-off, Spielende | `Gameinfo.field`, `.gameStarted`, `.gameFinished` |
| Score per half and total | `Gameresult.fh`, `.sh` |
| Rosters (number, name, pass number) | `PlayerlistGameday` of both teams |
| Captains, Bemerkungen | `GameSetup.homeCaptain`, `.awayCaptain`, `.note` |
| Penalties (half, time, team, number, penalty) | `TeamLog` rows with the `PENALTY` event, not deleted |
| Officials (position, name, licence, number) | `GameOfficial` |
| Officiating team, status | `Gameinfo.officials`, `.status` |

The screen page has previous/next game buttons, the game's officials violations,
and the assign and unassign actions; `?next=` returns to the game sheet (already
allowed by `safe_next`). Screen rosters also show birth year and sex.

The print views have no actions and add signature lines for both captains and the
Referee. Their rosters show number, name and pass number only, as the AFVD sheet
does.

### Differences from the AFVD sheet

- Two halves instead of four quarters, because only halves are stored.
- One sheet per game with both rosters side by side, not one sheet per team.
- A roster is the team's gameday roster, so it repeats on each of its games.

## Access

No new actions; the current decisions are applied on every new route.

| Content | Decision |
|---|---|
| Every page and print view | `matchreport.read` on the gameday |
| Player names, pass numbers, roster size, passcheck entries | `passcheck.read` |
| Assign and unassign actions | `officials.read_unmasked` |
| Officials and captain names | visible to report readers, as today |

A `gameinfo_pk` that does not belong to the gameday answers 404. Without this,
access to one gameday would open the games of every other.

## Data loading

A new read service in `matchreport/service/` loads a gameday's report data in a
fixed number of queries, whatever the number of games, and serves all five pages.
The licence lookup now inside `model_wrapper.py` is shared with it, not copied.
`model_wrapper.py` keeps serving the officials team list.

## Edge cases

- **No roster** (youth leagues have no passcheck): the screen says so; the print
  view leaves empty rows to fill in by hand. It is marked as a warning only if
  other teams on that gameday were checked and the team has started or finished a
  game, so placeholder teams on playoff days are not flagged.
- **No `passcheck.read`:** the roster area says the content is not permitted, on
  screen and in print.
- **Unfinished game:** score and times stay blank, not zero.
- **Missing team or player number** (placeholder team, unassigned penalty): blank cell.
- **Long roster:** the sheet runs onto a second page and repeats the table header.

## Constraints

- `assertNumQueries` on every database test; the count must not grow with games.
- 100% branch coverage of changed functions; files stay under 900 lines.
- Keep `?isExtern` (page without site header) working on the screen pages.
- Open PRs touching `matchreport` (checked 2026-12-12): #2925 moves roster access
  behind `core.roster_port` and changes `model_wrapper.py`; #2114 changes its
  tests. The roster query here must follow whichever side of #2925 is current.
- RBAC lane L11 still has R6-4 (W5) assigned to `matchreport/`; no PR with that id
  was found on 2026-12-12. The i18n plan waits for W5 before touching this app.
  There is no translation catalog on `master` yet, so copy is plain German now.
- `matchreport/AGENTS.md` and the in-app help are updated with the change.
- Verify printing on staging in Chrome, Firefox and Safari.

## Left to the builder

Template partials, print CSS details, service data shapes, and the split into PRs.

The menu entry keeps its name and BETA badge.

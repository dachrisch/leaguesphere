# Spielberichtsbogen vs. Flag-BSO 2026: gap analysis

> **Status:** completed — archived 2026-12-30.

**Date:** 2026-12-13.
**Rules:** [BSO Flag Football 2026](https://afvd.de/wp-content/uploads/2026/03/Flag-BSO-2026.pdf), Stand 06.01.2026.
**Compared with:** the sheets of [#3004](https://github.com/dachrisch/leaguesphere/pull/3004)
([design](./2026-12-12-match-report-sheets-design.md)). Read from code and templates, not reproduced in a running game.

## Verdict

The sheet cannot yet stand in for the official AFVD sheet. § 98 makes that sheet and its
Zusatzbogen mandatory. A league may prescribe a different, digital one only if the same
details can be entered on it. The missing pieces are below.

## Already covered

| § | Requirement | Where |
|---|---|---|
| 98 | Full name, jersey number and pass number per player | rosters |
| 105.1 | Points per half and total | score table (halves, as the BSO asks) |
| 105.1 | Penalty count per half | score table |
| 105.1 | Referee's name, signature, remarks | signature line, Bemerkungen |
| 106 | End of the game noted | Spielende |
| 81, 83 | Field objections, equipment and clothing remarks | Bemerkungen (free text) |
| 102.2 | Pass check recorded | gameday sheet only, see A3 |
| 113 | Crew size | officials check, where the league configures a minimum |

## A. Data exists, the sheet does not show it

| # | § | Gap | Source | Size |
|---|---|---|---|---|
| A1 | 105.1, 126 | **Unsportsmanlike conduct from scorecard v2 has a blank jersey number.** The numbers are free text in `GameEvent.payload["unsportsmanlike"]`; `TeamLog.player` stays empty and the report reads only `TeamLog`. Scorecard v1 sends a number and is not affected. | `GameEvent` | M |
| A2 | 105.1 | No penalty total per team on the game sheet ("nach Halbzeiten und in Summe") | existing counts | S |
| A3 | 102.2, 102.3 | Pass check (official, time, note) is not on the game sheet | `PasscheckVerification` | S |
| A4 | 126 | An ejection is only an ordinary penalty row. It must be noted with its reason. A second UNV warns in scorecard v2 but records no disqualification. | penalty name, numbers from A1 | M |
| A5 | 106 | Gameday results lack the half-time score the result report needs | `Gameresult.fh` | S |

A1 to A5 were added to #3004 on 2026-12-13. Ejections are derived from the penalty names
and jersey numbers; the reason ("Begründung") stays for the Referee to fill in.

## B. Blank fields for the print view, no new data

Added to #3004 on 2026-12-13 (B1 to B6). Plans for section A:
[jersey numbers (A1)](./2026-12-13-match-report-unv-jersey-plan.md),
[the rest (A2 to A5)](./2026-12-13-match-report-bso-existing-data-plan.md).

| # | § | Gap | Size |
|---|---|---|---|
| B1 | 98 | Column "A" (to be filled with A, 2 or J by hand) | S |
| B2 | 102.1, 102.2 | Initials under each roster's last player: Referee and the opposing team's official | S |
| B3 | 102.3 | Beanstandungen box signed by Referee, home and away | S |
| B4 | 98 | Coaches block (Zusatzbogen) | S |
| B5 | 99 | At least 15 roster rows instead of 12 (`PRINT_ROSTER_ROWS`). A minimum, not a limit. | S |
| B6 | 101 | A mark or rows for players added after the coin toss | S |

## C. Needs new data (later)

| § | Missing | Note |
|---|---|---|
| 98, 55, 16, 68 | "A" / "2" / "J" per player | Planned as roster Phase 11 ([#3035](https://github.com/dachrisch/leaguesphere/issues/3035)): `roster.Player` flags for A (incl. §68 No. 3/4 exceptions) and J, plus an explicit lower-team designation on `passcheck.TeamRelationship` for the borrowed-player "2"; the game sheet's A column prints them. |
| 98 | Coaches, other sideline persons (Zusatzbogen) | No model |
| 99, 76 | Nomination per game | We print the gameday roster on every game. The number of players is deliberately not limited: § 99 names 15 but lets league operators decide otherwise. Being on a sheet counts as taking part, and a borrowed player appears under every partner team playing that day. |
| 69, 55 | Limits: at most three "A" and two "2" players per game | Follows from the markers; a later check after Phase 11 (women and male players up to 19 exempt from the "2" limit) |
| 101 | Who arrived late, and from which half they may play | |
| 102.2, 102.3 | Opposing official at the pass check, objections as such | |
| 102, 105.1 | Signatures, and returning signed sheets within 24 hours | Today: print, sign, scan. "Alles als PDF" gives the unsigned bundle. |
| 106 | Host club (Heimverein) of the gameday | |

## Not examined

Game rules (BOFF, Turniervertretung), the fine catalogue beyond the sheet entries, pass
application rules, and the AFVD Zusatzbogen itself. League operators may add their own
requirements (§ 98).

## Suggested order

1. A1, as it loses data already recorded.
2. A2, A3, A5 and all of B: template changes that close most of what paper needs.
3. A4.
4. C, starting with nomination per game and the A/2/J markers (the markers are planned as roster Phase 11, #3035).

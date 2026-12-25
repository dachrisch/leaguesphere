# Matchday simulation on demo (2026-12-25)

End-to-end run of the complete user flow on `https://demo.leaguesphere.app` (v6.46.0): season,
gameday creation, editing, publishing, pass check, scoring, live ticker, tables and fan pages.

**Verdict: scoring holds up for a season, matchday setup does not yet.** Fix the two blockers and
the five high bugs before relying on the Designer for a real matchday.

| Matchday | Built with | Outcome |
|---|---|---|
| 1 | Designer, bracket repaired by hand | All 10 games finished |
| 2 | Designer, 6-team template as shipped | 8 games finished; final and third place each paired a team with itself |
| 3 | Classic form and wizard | All 11 games finished after correcting a deliberately tied semifinal; brackets and tables correct |

29 of 31 games finished. Scores reached the fan's ticker 0.9 to 2.0 seconds after the referee's tap
(two measurements).

The demo shows teams by description: "Pure and soaring high" is Crystal Eagles, "Bright stars of
the south" is Stellar Strikers.

## How each step held up

| Step | Result | Notes |
|---|---|---|
| Create season, assign teams | Works | Season created and six teams assigned to a league in the interface. |
| Design the gameday | Broken bracket | The 6-team template wires the playoffs wrongly, and referee assignment double-books teams. |
| Edit and publish | Works | Manual rewiring saved, survived a reload and published cleanly. |
| Pass check | Blocked until configured | Refused until an admin adds an eligibility rule. Smooth afterwards. |
| Prepare and score | Works | Crew, coin toss, all scoring plays, penalty, undo, offline, halftime, captains. |
| Live ticker | Wrong half shown | Scores arrive within two seconds, but the second half is labelled as the first. |
| Tables | Season yes, gameday no | The league table is right once configured. Gameday tables are unusable for Designer gamedays. |
| Fan pages | Game page crashes | Dashboard, statistics, calendar and share image work. A game with an untimed timeout returns error 500. |

## Bugs, most serious first

Every bug was seen on the demo. Causes are read from the code at the same release; where a cause is
an inference, it says so. No open issue covered any of these on 2026-12-25.

### Bug 1 [blocker] Built-in 6-team template lets a team play itself in the final

- **Steps:** Designer → Turnier generieren → “6 Teams - 2 Gruppen à 3” → publish. Let one team win its group 2–0.
- **Expected:** Semifinals take group ranks 1 and 2; third place takes the semifinal losers.
- **Seen:** Semifinals take the winners of group games 1 and 3, so an unbeaten team fills both. Third place first showed the losers of two group games, then Crystal Eagles twice.
- **Cause:** Index mapping in `gameday_designer/src/utils/tournamentTemplates.ts:43–55` contradicts its own comment (“Top 2 from each group”). The 8-team template uses the same pattern in code; we did not play it.

### Bug 2 [blocker] Public game page returns error 500 after a timeout without a time

- **Steps:** Take a timeout in the scorecard, leave the optional remaining time empty, open “Zum Spiel”.
- **Expected:** The game page opens.
- **Seen:** Error 500 for everyone, permanently. Confirmed on a second game: fine with a time, 500 without.
- **Cause:** `gamedays/service/gameday_service.py:634` passes an empty value to `_format_time_string`, which fails at line 650.

### Bug 3 [high] Gameday tables are meaningless for Designer gamedays

- **Steps:** Finish a Designer gameday, open Vorrunden-Tabelle and Abschlusstabelle.
- **Expected:** Two group tables and a final ranking.
- **Seen:** One row per team per game, playoffs mixed in. Final table: “no playoffs”. With a ruleset, ranks read 1, 2, 1, 1, 2, 1. The classic form’s tables are correct.
- **Cause:** Tables group by `standing`, which the Designer fills with the game name. The generator also drops the template’s stage category, so playoffs are saved as preliminary (`gameday_designer/src/utils/tournamentGenerator.ts:198`).

### Bug 4 [high] Referee assignment double-books teams and reports success

- **Steps:** Two fields in parallel → “Schiedsrichter zuweisen”.
- **Expected:** Nobody referees while playing.
- **Seen:** All six group games got a team that was playing on the other field at that moment. It also replaced the valid assignments, and no warning appeared.
- **Cause:** `gameday_designer/src/utils/refAssignment.ts:53` only excludes the two teams of the game itself and ignores kick-off times.

### Bug 5 [high] Live ticker falls back to “1. HZ” in the second half

- **Steps:** Start the second half, then let possession change.
- **Expected:** “2. HZ” until the end.
- **Seen:** The label returns to the first half after every change of possession, so after every score.
- **Cause:** Possession events carry no period; `gameevents/api/views.py:418` defaults it to 1 and `gameevents/service/projector.py:312` stores that.

### Bug 6 [high] A new season’s league has no table, and nothing says why

- **Steps:** Create a season, play games, open the league table.
- **Expected:** A table, or a hint about what is missing.
- **Seen:** “Tabelle wurde noch nicht erstellt.” It stays that way after adding the configuration if “Leagues for league points” is empty, although the form marks it optional.
- **Cause:** `league_table/service/league_table_service.py:99` treats the empty field as “no table”. Suggest defaulting to the league itself.

### Bug 7 [high] Pass check is refused on matchday if the league has no eligibility rule

- **Steps:** New league, publish a gameday, open the pass check.
- **Expected:** A warning at season setup or publishing.
- **Seen:** First noticed at the field: error 409, while the page keeps showing “Lädt …”. Only one of the eight demo leagues had a rule.
- **Cause:** Neither season setup nor publishing checks for it.

### Bug 8 [medium] Scorecard calls open playoff slots “dummy XLVII – dummy XLVIII”

- **Steps:** Open a gameday in the scorecard before the groups finish.
- **Expected:** “Gewinner SF1 – Gewinner SF2”, as on the public page.
- **Seen:** Internal placeholder names with Roman numerals.
- **Cause:** Likely: the display name comes from the shared “dummy” club that owns all placeholder teams.

### Bug 9 [medium] Tied semifinals are accepted and leave the final empty

- **Steps:** Finish a semifinal 12:12.
- **Expected:** A prompt for overtime or a winner.
- **Seen:** Accepted without a hint; final and third place stay as placeholders. Correcting the result in “Spielplan bearbeiten” fixes it.
- **Cause:** No tie check for knockout games when finalising.

### Bug 10 [medium] Corrected results do not reach the event feed

- **Steps:** Correct a finished game in “Spielplan bearbeiten”.
- **Expected:** All views show the new score.
- **Seen:** Schedule says 12:18, the game’s feed still says 12:12. The ticker reads from this data, so it is probably affected; we did not see it there.
- **Cause:** The classic form does not record a correction, unlike the results API.

### Bug 11 [medium] Gameday never becomes “completed” after scoring

- **Steps:** Finish all games in the scorecard.
- **Expected:** Status moves to in progress, then completed.
- **Seen:** It stays “PUBLISHED” with 10 of 10 games finished.
- **Cause:** Only manual result entry changes the status (`gamedays/service/result_update_service.py`); finalising does not.

### Bug 12 [medium] Team names are unreadable in the scorecard header on a phone

- **Steps:** Score a game at 390 px width.
- **Expected:** Readable names or abbreviations.
- **Seen:** “Phoe ix…” and “Stell ar”, covered by the logo and the BALL badge.

### Bug 13 [medium] Shared ticker link hides the score

- **Steps:** Open a direct link to a game in the ticker on a phone.
- **Expected:** The score is visible.
- **Seen:** The page scrolls the score card underneath the 64 px header.
- **Cause:** Scroll target has no offset for the sticky header.

### Bug 14 [medium] Licence reported as “expired since 01.01.2028”

- **Steps:** Start a game with the demo crew.
- **Expected:** “Valid from 01.01.2027”.
- **Seen:** A licence that has not started yet is called expired, with a date in the future.
- **Cause:** The app has no “not yet valid” state. The demo data also dates licences by the first gameday’s year.

### Bug 15 [medium] Designer preselects the wrong league and start time

- **Steps:** Create a gameday from a new season; apply a template.
- **Expected:** A league from that season; the gameday’s own start time.
- **Seen:** It chose Championship Division, which is not in the season. The template starts at 09:00 while the gameday says 10:00.
- **Cause:** `gameday_designer/src/components/dashboard/GamedayDashboard.tsx:230` falls back to the first league; the template uses its own default time.

### Bug 16 [low] Teams have different names in different places

- **Steps:** Compare Designer, schedule, scorecard and wizard.
- **Expected:** One name everywhere.
- **Seen:** “Phoenix United” and “The rising bird team from the north” are the same team, even within one table row. Searching “Phoenix” in the classic wizard finds nothing.
- **Cause:** Short name and description are mixed. Demo descriptions make it look worse.

### Bug 17 [low] Designer layout overlaps

- **Steps:** Open a new gameday at 1366 px width.
- **Expected:** Date and button side by side.
- **Seen:** The publish button covers the date, and the toolbar slides under the site header when scrolling.

### Bug 18 [low] English text in the German interface

- **Steps:** Classic form, templates, schedule.
- **Expected:** German throughout.
- **Seen:** “Application opens at”, “Allow teams to apply override”, “Group Stage A”, “3rd Place”, “Rank 1 Group Stage A”.

### Bug 19 [low] Placeholder teams offered as real ones

- **Steps:** Season setup, venue list, pass check, progress filter.
- **Expected:** Only real teams and clubs.
- **Seen:** “Gewinner HF1”, “P1 Gruppe 1” and “dummy” can be selected.

### Bug 20 [low] Small slips

- **Seen:** The dashboard shows “0 / 1 Spieltage gespielt” beside “10 / 10 Spiele beendet” on the day itself. The penalty list says “Disqualifkation”. The pass-check buttons have no accessible names.

## What already works well

- Every score added up: touchdowns, one- and two-point tries, missed tries, safety and pick-six, in both halves.
- Starting a game is guarded: missing crew, coin toss or direction are listed one by one.
- Undo keeps the entry visible, marked as deleted.
- With group ranks set, semifinals, final, third place and their referees filled in automatically and correctly.
- Games on two fields could be scored at the same time without mixing.
- The classic form and wizard gave a correct 11-game schedule with correct gameday tables.
- A corrected semifinal result resolved the final straight away.
- League dashboard, player and team statistics, calendar feed, share image and match report all loaded with the right data where we checked.

## Season table

After matchday 1 we recalculated all six rows by hand from the ten results, and they matched. This
is the table after all 29 finished games; its games column adds up to 58, two per game.

| # | Team | Games | W-L | Points | Quota |
|---|---|---|---|---|---|
| 1 | Phoenix United | 10 | 8-2 | 151:123 | .800 |
| 2 | Stellar Strikers | 12 | 9-3 | 166:116 | .750 |
| 3 | Thunder Titans | 10 | 4-6 | 103:121 | .400 |
| 4 | Velocity FC | 8 | 3-5 | 81:90 | .375 |
| 5 | Crystal Eagles | 11 | 4-7 | 114:137 | .364 |
| 6 | Quantum Wolves | 7 | 1-6 | 62:90 | .143 |

## Before the first matchday

Today these must be done by hand, and nothing in the app reminds you:

- Add an eligibility rule for the league, or the pass check is refused.
- Add a league-season configuration with a ruleset **and** fill “Leagues for league points”, or there is no table.
- After applying a Designer template, set the group stages to “Platzierungs-Phase” and rewire the semifinals to group ranks and third place to the semifinal losers.
- Don’t use “Schiedsrichter zuweisen” when games run in parallel.
- Enter a remaining time with every timeout.

## Limits of this test

- One game was scored completely in the scorecard interface. The other 28 went through the same requests the app sends, so their screens were not exercised.
- One team’s pass check was done in the interface, five through the API.
- Everything ran in a single evening in Chromium, not on real phones over a full day.
- Not tested: Swiss format, playing the 8-team template, push notifications, overtime, transfers, team registration, PDF reports, English interface.
- About 490 linked pages were opened as fan and admin; only bug 2 returned an error. The crawl hit its time limit before reaching every page.
- The test data is deleted by the demo’s reset at 00:00 UTC.

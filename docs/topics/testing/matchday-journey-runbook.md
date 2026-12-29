# Runbook: matchday user journey

A repeatable end-to-end test on the demo: create a gameday, play the games, check the results as a
fan. It answers one question: **can a league run its next matchday on this release?**

Run it before a release goes to production if the Designer, pass check, scorecard, ticker or tables
changed. The runs so far: [2026-12-25](./matchday-simulation-2026-12-25.md) with 20 bugs (#3423) and
2026-12-28 with 12 findings (#3484).

## Ground rules

- **Demo only, never production.** The journey creates and finishes games. The script accepts no
  other host.
- The demo is rebuilt at 00:00 UTC. Finish before that, and save screenshots as you go.
- Give your season its own name, and change only your own gamedays. Others use the demo too.
- If a click could overwrite someone else's game, do not try it out. Block the request in the
  browser and show the problem from the request and the code.
- Accounts are listed in the [demo deployment guide](../deployment/demo-deployment.md#demo-credentials).

## 1. Prepare

1. Compare the version in the footer of demo, stage and production. Note the demo's version; every
   finding refers to it.
2. Read the issues of the last run and the changes since then. Each fixed bug is a check for this run.
3. Get the script ready: [`matchday-journey/journey.js`](./matchday-journey/journey.js) needs Node
   and `playwright` with Chromium.

```bash
cd docs/topics/testing/matchday-journey
export JOURNEY_DIR=/tmp/journey      # session and screenshots, keep it out of the repo
node journey.js login                # prints the version
```

## 2. Set up a season

```bash
node journey.js season "Journey 2027"    # prints the season id
```

This creates the season, assigns eight teams to League One and adds the table configuration. The
screenshot `season.png` must show the warning about the missing configuration.

## 3. Create and publish the gamedays

```bash
node journey.js gameday <season> F6-2-2 2 "Journey 6"    # prints the gameday id
node journey.js gameday <season> F8-2-3 2 "Journey 8"
node journey.js publish <gameday>                        # prints the warnings
```

Create two more by hand, because the script does not cover them:

- **Swiss:** Turnier generieren → Schweizer System, 7 teams, 3 fields. Generate the next round after
  each finished one. An odd number of teams tests the bye.
- **Classic form:** Spieltag anlegen → klassisches Formular → "6 Teams 2 Gruppen 2 Felder".

Check:

- [ ] Season, league and start time are preselected correctly.
- [ ] Semifinals take group ranks, the final takes the winners, third place the losers.
- [ ] No team referees while it plays.
- [ ] The day ends at a sensible time, and publishing names real problems.
- [ ] The plan is unchanged after a reload.
- [ ] A draft is invisible to fans and to the referee, manager and user accounts.

## 4. Pass check

```bash
node journey.js passcheck <gameday> <team>    # once per team, ids 1 to 6 for the 6-team gameday
```

- [ ] The scorecard shows "Passcheck vollständig" and offers the checked players.
- [ ] An account without access gets a clear message.

## 5. Play the games

Score at least the 6-team gameday in the scorecard, two games at a time like on two fields. Leave the
rest to the API player, which sends the same requests as the app.

```bash
node journey.js score <gameday> <game> '[["h",4,"+1"],["a",2,"+2"],"HALF",["a",3,"x"],["h",5,"+1"]]'
node journey.js play <gameday>    # all remaining games, in bracket order
```

The game ids are in `/api/gamedays/<gameday>/games/`. Cover these cases, by hand where the plan has no
entry for them:

- [ ] Both extra points, a missed one, a safety, a penalty, undo.
- [ ] A timeout without a time. The public game page must still open.
- [ ] A reload between touchdown and extra point. The choice must still be there.
- [ ] Another device takes over a running game.
- [ ] Offline for a few entries, then online. The order must be kept.
- [ ] A tied group game, and a tied semifinal that goes to overtime.
- [ ] Two games finished at the same moment. Both must stay finished.

Keep the ticker open in a second browser window:

- [ ] A score arrives within about two seconds.
- [ ] The half is right, also after a change of possession in the second half.

## 6. Check the results

```bash
node journey.js table <gameday> [<gameday> ...]    # list every gameday of the season
```

Compare the output with `/leaguetable/league-one/<season-slug>/`. The script uses short team names,
the site full ones. Teams with the same SQ can be in a different order, because the script does not
know the league's tie-break rules.

- [ ] Group table, final ranking and league table are right.
- [ ] The gameday is "completed" and the league page counts all games.
- [ ] Statistics match the scores. Missed extra points do not count as made.
- [ ] The Designer shows the results that came from the scorecard.
- [ ] A result entered in the Designer ends up in **that** game. Look at the request, not only at the
      success message.
- [ ] A correction in "Spielplan bearbeiten" reaches schedule, ticker and feed
      (`/api/game/<game>/feed`).
- [ ] Swiss standings are public.
- [ ] Links from the gameday and league pages open without an error, as fan and as admin.
- [ ] The main fan pages work in English.

## 7. Report

1. Reproduce each finding once more and find its cause in the code. Mark a guess as a guess.
2. Rate it: **blocker** (wrong or lost results, matchday stops), **high** (needs a workaround on the
   day), **medium** or **low**.
3. Search the open and closed issues, then create one parent issue with a sub-issue per finding:
   steps, expected, seen, cause, suggested fix.
4. State the verdict, the games played (interface and API separately) and what was **not** tested.
5. After the fixes are released, rerun the failing cases on the demo. A merged fix is not a tested
   one: the fix for #3496 brought a new bug that only the retest found.

## Pitfalls

| What you see | Why |
|---|---|
| Touchdowns without a player number, empty statistics | The roster was not loaded yet, or the team has no pass check. |
| The scorecard is read-only | The game belongs to another device. Every new browser session is one. Use "Spiel übernehmen" and confirm. |
| `play` leaves a game open | Somebody started it in the scorecard. Finish it there. |
| "Ergebnis abschicken" stays disabled | A captain is missing, or a knockout game is tied. |
| Overtime does not start | It needs a second tap on "Overtime starten". |
| A page never becomes idle | The live connection stays open. Wait for an element, not for network idle. |
| Times in the ticker are an hour off | The browser runs in UTC. The script sets Europe/Berlin. |
| Teams have odd names | The demo uses descriptions as full names: "The rising bird team from the north" is Phoenix United. |

When a command fails, look at `failed-<command>.png` in `$JOURNEY_DIR` first. If a label changed in the
app, fix the script and this page together.

## Never tested so far

Real phones, a team account doing its own pass check, push notifications, transfers, team
registration, PDF reports and officials with a licence. Pick one of these for the next run.

# Liveticker visual rework: todo

Branch `feat/liveticker-visuals`. Source of the items below: issue #3038, liveticker part.
The two scorecard items in that issue are not part of this work.

## Design

- [ ] Pick a direction from the interactive mocks (A score-first, B tabs, C evolution of v2)
- [ ] Define what each view shows for the three data levels: result only, points only, full play-by-play

## #3038 liveticker items

- [ ] Rename "Anpfiff" to "Kick-Off" (`liveticker/src/v2/eventTypes.ts`). Open: also rename "Anstoß <time>" in `Scoreboard.tsx` and `ContextHeader.tsx`?
- [ ] Interception: show spot and return as entered ("bis B15 · 5 Yards Return"). Backend: the scorecard stores it, `liveticker/api/serializers.py` drops it (`interception` missing in `_EVENTS_WITH_INPUT`)
- [ ] Always show the full team name (`full_name`)
- [ ] Coloured team crest in the scoreboard, as in scorecard v2 (`.teamlogo-crest`)
- [ ] Coloured background for points in the event log, as in scorecard v2 (`.row-home`, `.row-away`)
- [ ] Clearer possession highlight (football icon and colour)
- [ ] Field tabs (`.lt-live-tab`): inactive tabs flash when points are scored there
- [ ] Show the second half only once it was started in the scorecard (the feed sends `sh: 0`, not `null`, during the first half)
- [ ] Add a link to the schedule (Spielplan)
- [ ] Event icons (`.lt-code`) as in the scorecard v2 log (`.ev`)

## Open questions

- "Halbzeit erst anzeigen ...": two readings. (1) The second-half score column appears too early (`sh: 0`). (2) The "Halbzeit" log entry, which fires on "2. Halbzeit gestartet", is meant.
- Kick-Off: only the log entry, or also "Anstoß <time>"?

## Backend work found while drafting

- `TeamlogSerializer` selects `value` but does not send it. Sending it gives points per tick without parsing the text.
- Score chart and statistics need all ticks of the selected game (`getAllTicksFor`), not the default 5.

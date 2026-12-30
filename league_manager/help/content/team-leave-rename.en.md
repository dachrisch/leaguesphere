# Team leaves a club and is renamed

When a team moves to another club and gets a new name, it stays the same team: results, standings, match reports and the roster remain attached to the same team id. Players move with the team; this creates **no** player transfers or transfer bans.

## Workflow

1. A club manager of the current club (for a Spielgemeinschaft, of a member club) or a league admin opens **Change club** on the team under **My teams** (`/teammanager/`) (the club page also links it as **Rename or move team**).
2. Enter the new identity: short name, team name and an optional display name.
3. Choose a destination club or create a new club with its data; leave it empty for a rename only.
4. Enter a reason and effective date and submit the request.
5. A league admin approves or rejects the request under **Team change requests**.

The request is rechecked server-side; foreign ids and unauthorised calls are refused.

## Name history

The league table shows the name valid at the end of each season. In the current season a **formerly …** hint follows the current name; historical seasons show only the name of their time. Match reports use the name valid on the gameday date. Search in the table, team list and `/api/teams/` also matches former names.

## Spielgemeinschaften

An SG team has no single club. A club change is therefore not possible for SG teams; a rename only is recorded in the history of all member clubs and leaves the membership unchanged.

## History and Moodle

The change records **Team removed** (old club), **Team added** (new club) and **Renamed** with old and new name, effective date and reason in the club history. The old `Team.description` remains a matching alias for the Moodle sync. With `MOODLE_TEAM_WRITEBACK_ENABLED` enabled, the new team name is written to linked officials; unlinked officials are flagged in the UI.

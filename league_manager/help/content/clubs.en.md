# Clubs

Every club has a public page at `/club/<slug>/`: profile, venue, key figures and all teams at a glance. You reach it via the club name on the team page. All venues are also on the [venue map](/help/venue-map/).

The page shows:

- the club profile with logo, name, homepage and association,
- the club address and the **venue** where games are played,
- **key figures**: the club's referees, gamedays hosted at the venue and games played,
- **teams, players and sideline personnel by category** (men, women, youth),
- the **club's referees**, grouped by their assigned team,
- all club teams: one click opens the current season's [roster](/help/roster/).

For guests, names and pass numbers in the roster are obfuscated — just like everywhere else on the platform. Referee names on the club page are masked for guests too; anyone with `officials.read_unmasked` for a team or the club (staff, league admin, team manager for their own team, club manager for their own club) sees them unmasked.

## Spielgemeinschaften (SG)

A Spielgemeinschaft is a **team of its own** jointly fielded by 2 to 5 clubs. The member clubs remain separate clubs: players keep belonging to their home club and are only loaned to the SG (a loan, not a transfer, with no transfer ban). A move between two member clubs of the same SG, or from the SG to a member club other than the player's home club, is still a real transfer with a ban.

The SG appears on every member club's page marked **SG** with the list of its member clubs; the roster link opens the SG's squad like an own team. The SG has its own name and an optional own logo that never falls back to a single member club's logo.

Member clubs and their teams are configured in the league administration. For the loan, a team relationship of the SG to the member clubs' teams is stored per league; partners marked as lower teams get the **2** marker on the game sheet. Each member club's club manager can appoint team managers for the SG and manage the SG's referees.

## Managing referees

Authorised users (the club manager of the club, league admins of a team's league and staff) can reassign any club referee to another team **of the same club or of a Spielgemeinschaft the club participates in** on the club page. A direct POST with a foreign referee or team id is refused server-side. Every successful reassignment writes exactly one change-history entry (`referee_reassigned` with referee and old → new team); assigning the current team is a no-op without a history entry.

Moodle sync: if the referee is linked to Moodle (`external_id`), LeagueSphere writes the profile fields `teamname` (full team description) and `teamid` back when `MOODLE_TEAM_WRITEBACK_ENABLED` is enabled. This also applies to a Moodle report run: if the Moodle profile differs from the local assignment, the sync corrects Moodle for existing referees. LeagueSphere stays authoritative: a later Moodle sync never overwrites the local team assignment, it corrects Moodle again. While the sync is off, the divergent local assignment stays and appears as `team_writeback_issues` in the report; newly created referees without a local assignment still adopt the matching Moodle team. Referees without a Moodle link are changed locally only and flagged in the UI; a failed Moodle write leaves the local change in place and is reported as a warning. The sync is disabled by default.

## Editing a club

Authorised users see the **Edit club** link (`/club/<slug>/edit/`) on the club page: name, **display name**, homepage, club address, venue, association and logo, plus the **display names of the club's own teams**, are edited there. A map shows the venue; the marker is positioned from the venue address and can be dragged or placed by clicking. The coordinates are taken from the marker. The homepage must be an `http` or `https` URL; other schemes are refused. Every successful change appears in the history afterwards.

The **club manager** of the club, league admins of a league in which a club team plays, and staff may edit. Guests, regular accounts and managers of other clubs do not see the link and are refused on direct access. The club manager can also maintain the display names of Spielgemeinschaften the club participates in; every change is recorded in the history of all member clubs.

## Fan-facing display names

Fans see a **brand** in the liveticker, schedule, widget, result card, calendar and notifications instead of the full team description. The resolution is deliberately simple and deterministic:

1. the **team's display name**, when set (e.g. "Lichtenberg Lions" or "Lichtenberg Lions II"),
2. otherwise the **club's display name** without legal suffix (e.g. "Nürnberg Renegades" instead of "Nürnberg Renegades e.V."),
3. otherwise the **legal club name**.

Spielgemeinschaften and teams without a club always keep their own name and never fall back to a member club. A club team with a category (men, women, U13, …) shows it as a badge (e.g. "Augsburg Centurions" + **U13**). When two teams in the same view or game resolve to the same name, a category or a unique Roman suffix (II, III, …) is appended automatically. Brands are never guessed from free-text names; they are edited only through the optional display names.

The **club page** keeps the legal club name as its heading and lists teams with their fan brands and the Spielgemeinschaft structure. Management surfaces (passcheck, roster, team management) continue to show the full, unique `Team.description`; it also remains the Moodle matching key.

## Change history

Staff, league admins and the club manager see the **History** link `/club/<slug>/history/` on the club page: date, person, action, old → new values and note of changes to the club. Changes to a club's SG membership appear there as **SG member added** or **SG member removed**. The history is visible only to these accounts; guests, regular accounts and managers of other clubs do not see it. The **club manager** role applies only to their own club (profile, history and roles of the club).

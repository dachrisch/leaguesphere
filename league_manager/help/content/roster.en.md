# Roster

The roster is a team's squad: who plays, with which jersey number, since when
and in which season. You reach it through **Team → Overview** and then the
team.

## Maintaining the squad

1. Pick a team. The team's **seasons** are listed at the top; the newest is the
   current one.
2. **Add person** creates a new roster entry: name, year of birth, sex, pass
   number, jersey number and the **A** and **J** markers for the game sheet.
3. The pencil icon edits an entry. Changes to **pass number**, **jersey
   number**, **A** or **J** become a request to the league organisation and
   only apply after its approval; the team saves every other field directly.
   The league organisation can edit these fields directly. While a request is
   open, an **Change open** badge sits next to the name in the roster; the
   history shows the old and the new value.
   In the **passcheck**, players with an A or J marker carry a badge. How many
   A players may be selected per game sheet at most (default 3) is set by the
   league organisation in the season's league settings. Once the maximum is
   reached, further A players cannot be selected; the affected rows show a hint
   about the reached maximum, and no summary message appears at the end of the
   page.
4. The person icon with the arrow down marks a departure (**give a reason**).
   The entry does not disappear: it stays in the squad with its leaving date
   and can come back through **Reactivate**.
5. The clock opens the **history**: every change with its old and new value,
   who made it and when.

Without a jersey number an entry shows up as an open item in the home page's
roster check.

## Player details and statistics

Clicking a person's name in the roster opens their detail page. It belongs to
the person, not to a single roster entry: after a transfer all teams and games
stay reachable under the same address.

1. At the top are the **seasons** in which the person has an entry or a game;
   the season is part of the address and can be switched there.
2. The header shows what the roster row shows: team, jersey number, pass
   number, **A**/**J** markers, joining and leaving dates and the gamedays per
   league. Guests see obfuscated names and no pass number.
3. Below that are the season's **statistics** and one row per game with date,
   gameday, opponent, home/away, result and your own numbers. Touchdowns, extra
   points, safeties, interceptions and first downs count like in the league
   statistics; passing, rushing and receiving numbers come from the structured
   entries of scorecard v2. There is no rating.
4. Games without recorded events stay in the list and are marked **no
   events**; the statistics state for how many games events exist. Old games
   without a confirmed passcheck cannot be attributed - their numbers are
   deliberately missing instead of guessed.
5. If a jersey number was assigned twice on a gameday, the affected events are
   not counted; a **Data quality** note names gameday, team and number.

The numbers only come from the jersey confirmed through the passcheck on the
gameday - the jersey number from the season squad does not count.

## New season

If a season has no players yet, the roster offers **Carry over players from
&lt;previous season&gt;**. What is carried over is the last season's active squad -
including players without a gameday appearance. Anyone who left the team is
listed as *Inactive* and is not carried over; to bring them back, reactivate
them in the season their departure is recorded in. Existing players are
skipped, duplicate jersey numbers are reported instead of silently renumbered.

## Transfers

**Transfer** starts a team change, in two steps:

1. **Giving team:** pick the new team, confirm that the state association has
   been informed, and **Initiate transfer**. Until then the entry stays with
   the old team.
2. **Receiving team:** sees the incoming transfer under **Transfers** in the
   menu and may **Reject** it (with a note).
3. **League organisation:** approves the transfer (**Approve**) or rejects it.
   Only the league organisation completes the change.

Only with the league organisation's approval does the entry change teams: the
old row gets a leaving date (reason team change), the new one a roster entry in
the receiving team. The new entry lands in the receiving team's current season
(even if the old row comes from an earlier season); gamedays and history stay
visible across both entries. Another transfer is possible afterwards.

After the **transfer deadline** (§60b) - the last day the league organisation
sets in the season's league settings - an approval is only possible with a
hardship reason. The deadline applies to the receiving team's league in the
season of the transfer.

## Transfer bans

A transfer can trigger a **transfer ban** (§60a): the receiving team may not
field the person for the next gamedays. The ban is computed from the schedule,
not stored:

- The **transfer form** states before the decision whether a ban applies, for
  how many gamedays, until which gameday and which gameday is the first
  eligible one.
- In the **roster**, the row carries a red **Banned** badge. Expanding it shows
  rule, reason, end and the first eligible gameday.
- The **league organisation** can **Adjust** the ban under the badge (new end
  date and reason, both required) or **Lift** it.
- For young people up to and including 19, the configured youth value of the ban
  applies; the minimum of 3 gamedays for male players only applies from 20.
- If a gameday is rescheduled, the end of the ban moves with it.
- An internal club promotion (e.g. youth into the same club's senior team) is no
  transfer and triggers no ban.
- In the **passcheck** on the gameday the banned person is blocked: they cannot
  be selected and the row shows the ban with rule and end date. After the ban
  ends they are selectable again.

## Sideline staff

Not only players belong to the squad: coaches, physios, team doctors, carers,
cheerleaders, social media and others are maintained as **sideline entries**.
The **Sideline staff** tab in the roster is for them.

1. **Add person** and pick e.g. *Physio* under **Sideline role**. A sideline
   entry needs no jersey number.
2. Sideline entries do not count as players: they appear neither in the player
   list nor in the player strength.
3. In the **passcheck** on the gameday they are listed under **Sideline
   staff**: clicking a row opens the detail dialog where you select or skip the
   person (as with players), saved with the pass list. After selecting, the
   dialog jumps to the next person with a short delay and closes after the last
   one. As soon as at least one person is selected, a green badge with a check
   and a count appears behind the heading (as in the player list); without a
   selection there is no counter. The table shows role, name and pass number.
   In the confirmation dialog before submitting, **Sideline staff count**
   appears next to **Player count** with the number of selected people. The
   selected sideline people appear in the **match report** on screen directly
   below the squad table (with a small margin) in the **Sideline staff**
   section, and in the printout likewise under **Sideline staff** with name,
   pass number and function; the passcheck/note line sits below both tables on
   screen. Every table has **#** as its first column. On screen the team name
   carries a badge with the total number of players (behind **Sideline staff**
   the number of selected people); the printout has no number badges and the
   sideline table always ends with two empty rows to fill in.
4. A banned person cannot be selected; the ban is shown on the entry and in
   the detail dialog.

On a season change, sideline entries are carried over with their role.

## Import

On the roster page **Import players** opens a preview of the rows from the
import interface. Existing pass numbers are marked **Already present** and are
never created twice; you select the new rows and import them. New people land
in the season's squad, every created row appears as **Imported** in the
history; a sideline entry needs no jersey number. While no import source is
configured, the page shows **Import not available yet**.

## Game sheet markers

The **A** column on the game sheet is filled from data:

- **A** – foreign player marker (§68, §98): set on the person under
  **A – foreign player marker**; exceptions under §68 no. 3 and 4 stay
  unmarked.
- **J** – youth pass (§16, §98): set under **J – youth pass** and not derived
  from the year of birth.
- **2** – player of a lower team (§55, §98): appears for loaned players when
  the lending team is explicitly marked as a lower team in the receiving team's
  team relationship.

When creating an entry the team sets the markers itself. Later the team can
request changes to **pass number**, **A** and **J** in the player form or via
the pass-number button; the league organisation approves or rejects them in
the **Pass number requests** menu (where the team also sees who decided). The
league organisation can edit the fields directly. Several markers appear
together in a fixed order (e.g. AJ2).

## Frequently asked questions

**Why do I see no names?**
Names and pass numbers are fully visible only to signed-in users; for guests
they are obfuscated.

**Where do I check eligibility on the gameday?**
Not here: the [passcheck](/help/teams-officials/) does that on the gameday.

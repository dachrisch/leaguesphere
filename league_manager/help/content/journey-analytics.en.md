# Analytics

The **Analytics** area shows how LeagueSphere is used system-wide and how ready the leagues are for gamedays. You reach it through the **Analytics** → **Journey Dashboard** menu. It is only visible to users with the `analytics.read` permission (currently staff); teams and players do not see it.

## What you find there

1. Choose the time window **Last 7 days**, **Last 30 days** or **Last 90 days** at the top.
2. **Season readiness** shows registered teams, active roster rows, sideline entries and gameday selection for the current season.
3. **Roster management** shows roster changes, transfers, requests, bans and sideline presence — also broken down by league.
4. Other dashboard areas summarise usage and sessions of the management screens.

## Game progress and club metrics

At `/gamedays/progress/`, after signing in, the dashboard shows gamedays in the next 21 days (7 days back, 14 days ahead) and can be filtered by **league**, **season** and **club**. With a club selected, the **club overview** appears:

- **21-day window**: upcoming gamedays at the venue, live games, recent results and referee coverage of the club's and SG's games (filled required positions, fully covered games, license check).
- **Season aggregates**: teams, players and sideline personnel by category, referees, and games, wins/losses/ties and points across all club teams. Spielgemeinschaften count for every member club.

Only existing data is evaluated; only numbers and internal IDs are shown, never names, notes or pass numbers. What the numbers mean is explained under [Roster](/help/roster/).

## Frequently asked questions

**Why don't I see the menu item?**
The dashboard requires `analytics.read`. Without it there is no menu item and the API refuses access.

**Why are some tiles still empty?**
A time window only counts events from the last 90 days. Season readiness refers to the current calendar year's season.

**Why are some clubs missing from the club filter?**
All clubs are offered; metrics appear after selecting a club. Clubs without teams or a season show empty or zeroed metrics.

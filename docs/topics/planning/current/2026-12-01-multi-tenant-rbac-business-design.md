# Multi-tenant RBAC — business design

| | |
|---|---|
| **Status** | Agreed with Chris and the league admins (2026-12-08); every decision is confirmed |
| **Date** | 2026-12-01 |
| **Audience** | League admins, product owner, anyone who is not a developer |
| **Technical companion** | [Implementation plan](./2026-12-01-multi-tenant-rbac-implementation-plan.md) and [requirements](./2026-11-27-multi-tenant-rbac-requirements-and-plan.md); the plan on one page: [overview](./2026-12-08-multi-tenant-rbac-overview.md) |
| **Tracking** | [#2594](https://github.com/dachrisch/leaguesphere/issues/2594) |

## Every league runs its own house

Today, anyone marked as "staff" in LeagueSphere can change any league. After this project, each of
the 13 leagues manages its own gamedays, teams and referees, and people get rights only where they
have a role. Fans see exactly what they see today.

## What changes

| Today | After |
|---|---|
| One switch, "staff", gives a person full rights in **every** league. | Every person has a **personal account** with one or more roles, each for a specific league or team. |
| Teams log in with a **shared team account** whose username is the team's name. | Team managers manage their own team with their own login. A team can have several managers. |
| Referees sign in through Moodle; their LeagueSphere access is not tied to a person's account. | Referees still sign in through Moodle; signing up for a gameday lets them score and run the pass check at its games. |
| Special cases are handled by name: the account *offd* may see referee names, for example. | Special cases get a named role, such as the officials coordinator. |
| Any league's staff can see and change every league's data. | A league admin of league A cannot see league B's drafts or change league B's data. Every change of a role is recorded: who granted what to whom, and when. |

**Stays the same:** public schedules, results, standings, the live ticker, embedded widgets and the
public data feed. Logins, the Moodle sign-in for referees and the look of the app don't change
either. Hosting and the database stay as they are.

## The roles

The five roles come from the bachelor thesis the project is based on; the decision session added a
sixth, the scorekeeper. One person can hold several roles: someone can manage two teams and
referee games in other leagues.

A role is a **bundle of rights**. When a case does not fit a bundle, a single right can be given
on its own, for example "may assign referees in DFFL2" without the rest of the league admin bundle.
Nobody can pass on a right they do not have, outside their own league or team, or to themselves.

**Missing a right? Ask for it.** When something is refused, the page offers "Request access" for
exactly that right. The request goes to everyone who could give it: for a team, its team managers
and the league's admins; for a league, its admins; for the platform, the platform admins. If
nobody holds it at that level, it goes one level up. The first one to answer decides, and a yes
becomes a normal, recorded role. Nobody approves their own request, and unanswered requests
expire after 14 days. (D34)

| Role | Can | Cannot | Gets the role |
|---|---|---|---|
| **Fans & public** (no role, no login) | See everything published: schedules, results, standings, live ticker, widgets | See drafts, rosters, pass checks or referee names | — |
| **Spieler** (player) | See their own team's roster and their own data | Change rosters or see other teams' internal data | Nobody hands it out: a person is a player when their account is linked to their player record |
| **Teammanager** (team manager) | Edit their team's roster and jersey numbers, approve transfers for their team, see their team's pass checks | Edit gamedays, results or other teams | From the league admin, per team. The role follows the team when it changes league. |
| **Schiedsrichter** (referee) | Sign up for gamedays, see own assignments, run pass checks at their games, see names of the crew they work with | See a league's unpublished gamedays or assign referees | Nobody hands it out: a person is a referee when they sign in through Moodle as before, or when their account is linked to their referee record. Rights for a gameday's games come from *signing up* for that gameday. |
| **Scorekeeper** | Score the games their team officiates, at the field | Edit the roster, results of other games, anything else | From their team's team manager, per team |
| **Liga-Admin** (league admin) | Run one league: gamedays, results, teams, referee assignments, league rules and eligibility, team manager roles | Touch another league, or create leagues | From the System-Admin, per league. Works in the app and in a separate league settings area; does not get the technical Django admin. |
| **System-Admin** (platform admin) | Create leagues, appoint league admins, manage platform settings and database access. Inside a league, acts like its league admin. | Act unseen: everything they change inside a league is recorded. Their cross-league view is the technical admin, which only they can open. | Only a few named people |

## Who may do what

✓ allowed · **own** = own team, game or record only · – not allowed

| Task | Public | Spieler | Teammanager | Schiedsrichter | Liga-Admin | System-Admin | Scorekeeper | Officials coordinator |
|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| **Following the league** | | | | | | | | |
| See schedules, results, standings, live ticker | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| See combined / national standings (published) | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| See gamedays that are not published yet | – | – | – | – | ✓ | ✓ | – | – |
| **Gamedays and results** | | | | | | | | |
| Create, edit and publish gamedays (whoever created a gameday keeps editing it) | – | – | – | – | ✓ | ✓ | – | – |
| Enter or correct results | – | – | – | – | ✓ | ✓ | – | – |
| Score a game at the field (also: Scorekeeper of the officiating team) | – | – | own (officiating team) | own (signed-up gameday) | ✓ | ✓ | own (officiating team) | – |
| Unlock a game held by a lost phone | – | – | – | – | ✓ | ✓ | – | – |
| **Teams and players** | | | | | | | | |
| See a team's roster | – | own | own | – | ✓ | ✓ | – | – |
| Edit roster and jersey numbers | – | – | own | – | ✓ | ✓ | – | – |
| Approve a player transfer | – | – | own side | – | ✓ | ✓ | – | – |
| See pass check results | – | – | own team; games their team officiates | own (gamedays they signed up for) | ✓ | ✓ | games their team officiates | – |
| Run the pass check at a game | – | – | games their team officiates | own (gamedays they signed up for) | ✓ | ✓ | games their team officiates | – |
| **Referees** | | | | | | | | |
| Sign up for gamedays, see own assignments | – | – | – | own | ✓ | ✓ | – | – |
| Assign referees to gamedays | – | – | – | – | ✓ | ✓ | – | – |
| Set who officiates a single game (done when starting the game at the field) | – | – | own (officiating team) | own (signed-up gameday) | ✓ | ✓ | own (officiating team) | – |
| See referee names in full | – | – | own team's games | own | ✓ | ✓ | – | ✓ |
| **League and platform** | | | | | | | | |
| League settings, rules, eligibility, league groups, team relationships | – | – | – | – | ✓ | ✓ | – | – |
| Create and rename teams, set logos | – | – | – | – | ✓ | ✓ | – | – |
| Give team manager and scorekeeper roles, co-admins of own league | – | – | own team (co-managers, scorekeepers) | – | ✓ | ✓ | – | – |
| Create a league, appoint league admins | – | – | – | – | – | ✓ | – | – |
| Platform settings and database access | – | – | – | – | – | ✓ | – | – |
| Licence checks, Moodle report (officials department) | – | – | – | – | – | ✓ | – | ✓ |

## Rules for special cases

- **A team belongs to the league it plays in that season.** Teams move between leagues from one
  season to the next; the season's league decides which league admin is responsible.
  *Example:* a team moves up from DFFL2 to DFFL. In the new season the DFFL admin manages it. The
  DFFL2 admin still sees last season's games but can no longer change the team.
- **Referees work across leagues.** A referee sees the gamedays they signed up for, in any league,
  and nothing else that is unpublished.
- **Cross-league features keep working.** League points that count across leagues, players who may
  play in another league, and team relationships stay. Each one is listed on purpose and gives
  access to exactly that feature.
- **A transfer needs both sides.** Each side is approved by its team manager or by the admin of
  the league that team plays in. If the teams are in different leagues, both leagues are involved.
  *(D26: confirmed by Chris and the league admins.)*
- **Platform admins are few and leave a trail.** A platform admin can step into any league as its
  admin, and everything they change there is recorded. Their cross-league view is the technical
  admin, which only platform admins can open. Being a platform admin is still powerful, so only a few named people get it. *(D5, confirmed 2026-12-08.)*
- **Rights change immediately.** A granted or removed role applies on the person's next click, and
  every change is recorded.
- **A league can leave and take its data.** Before leagues are separated, one league's complete data
  can be exported without manual database work.
- **Youth leagues are just leagues.** Each youth league is its own league with its own admins;
  someone who runs both holds a role in both. Nothing is specific to one sport or age group; the
  load test includes a youth league. *(D27: confirmed by Chris and the league admins.)*

## Decided so far

Taken with Chris on 2026-12-06 and 2026-12-07; the technical record is the requirements'
[decision log](./2026-11-27-multi-tenant-rbac-requirements-and-plan.md#decision-log).

- **Referee and player are not handed out.** They follow from the Moodle sign-in or a linked
  referee or player record. Only league admins, team managers and platform admins are
  appointed. (D11)
- **Referees keep signing in through Moodle.** Nothing changes for them; LeagueSphere
  recognises them as the referee the Moodle sign-in names. (D16)
- **Only internal data is fenced off per league.** Drafts, rosters, pass checks, referees'
  personal data and private templates are visible by role. Everything already public stays
  public as it is. (D12)
- **Missing rights can be requested** from the page that refused them; whoever could give the
  right may approve it. (D34) Because not every role can be checked before the first gamedays,
  a right can also be asked for on the "my access" page, and the gameday screens show "Request
  access" where an action is missing. (D44) Someone without an account scans the team's join
  link or QR code, creates an account and asks to join; the team manager approves. (D45)
- **Rights come in bundles, with single rights for exceptions.** Only rights you hold yourself,
  in your own league or team, can be passed on, never to yourself. (D17)
- **The officiating team scores at the field.** Its team managers and the scorekeepers they
  appoint, the referees signed up for the gameday and the league admin may score a game. (D18)
- **Gameday creation through the app's data interface is limited now**, before the rest of the
  project: staff and everyone who has created a gameday before may still do it, nobody else.
  (D15, changed by Chris on 2026-12-07)
- **Day-one roles come from a list reviewed per league** (decision 1 below, as recommended);
  the old "staff" switch keeps deciding until the very end. (D7)
- **Duplicate league entries are cleaned up first** (decision 6, as recommended). (D8)
- **A league's current season** is its newest season with teams; the league admin can move it
  forward, never back. (D10, amended after the review)
- **The officials department** gets a platform-wide "officials coordinator" role instead of the
  special *offd* account. (D13)
- **League admins do not get the technical admin.** They configure their league in a separate
  league settings area that shows only their league. (D14)

### Confirmed on 2026-12-07: everything users notice

Chris went through every suggestion that changes what users see or do and confirmed it, three of
them changed:

- **Personal logins by invitation link.** A league admin or team manager invites someone; the
  person gets a one-time link, sets their own password and has the role. (D20)
- **Shared team accounts are switched off league by league**, between seasons, once every team in
  the league has a personal team manager. They can be switched back on. (D21)
- **A league settings area** holds the league's rules, season settings, point adjustments,
  eligibility and team list. (D22)
- **Two holes are closed right away:** unpublished gamedays are no longer visible to everyone
  through the app's data interface, and only people involved in a gameday can change its team
  lists for the pass check. (D29, D28)
- **A referee's rights come from signing up for the gameday** *(changed by Chris)*. A referee
  who signed up may score and run the pass check at every game of that gameday. The league admin
  can remove a wrong signup, and every score entry records who made it. (D30) Signing up
  closes on the gameday's date, so nobody can sign up afterwards to change old results. (D43)
  Only a referee with a licence valid on that day can sign up; coaches who also use Moodle
  cannot. (D47) Because teams swap games at the field, every team playing that gameday may
  score its games too; a finished game can only be corrected by the league admin. (D46)
- **Everything is switched on at once** *(changed by Chris)*: there is no test league, so after
  a pre-season rehearsal on the test system (D55) every league moves over on the same day, before the first gameday. (D33) There is no
  exception: the role and invitation screens also start on that day (Q26, decided 2026-12-08).
- **Gameday creation** stays open for staff and everyone who has created gamedays before
  *(changed by Chris)*. (D15)
- **A team belongs to the league of its newest season**, and only that league's admin manages it.
  Old seasons' team lists cannot be deleted by league admins. (D31, D32)
- **Leagues cannot reach into each other's teams or rules.** Moving a team that plays in another
  league, or changing shared rules, needs the other league or the platform admin. (D31)
- **Access requests** expire after 14 days; one open request per right. (D34)
- **No player logins, transfers approved by each side, youth leagues separate** — Chris agrees,
  and the league admins confirmed on 2026-12-08 (questions 3–5 below). (D25, D26, D27)

### Confirmed on 2026-12-08: nothing that works today is lost by accident

A [regression check](./2026-12-08-multi-tenant-rbac-regression-check.md) compared every function
that works today with the plan. Chris decided the cases where the plan would have taken something
away without a decision:

- **The officiating team keeps running the pass check** at its games, with its team managers and
  scorekeepers, as today. Signed-up referees and the league admin may as well. (D35)
- **Whoever created a gameday keeps editing it.** (D36)
- **Team managers see the referees of their own team's games by full name**, as team accounts do
  today. (D37)
- **Association accounts** become officials coordinators. (D38)
- **Templates** are shared globally by platform admins and with an association by its league
  admins. (D39)
- **League admins create and rename teams** in their league settings. (D40)
- **People linked to a team in their profile** keep their team home page until they get a proper
  role. (D41)
- **Shared team accounts cannot hand out roles.** (D42)

### Confirmed on 2026-12-08: the technical decisions and the last open questions

Technical only; none of these changes what users see. Chris confirmed them as suggested. The full
list with alternatives is in the requirements' [technical decisions](./2026-11-27-multi-tenant-rbac-requirements-and-plan.md#technical-decisions).

- **Team scope, public pages, cross-league features, the platform admin's reach, the database**
  stay as described in decisions 2–5 and 7 below. (D2–D5, D9)
- **Some technical extras wait for later** (nested addresses, a new error format, per-league
  rate limits). (D23)
- **Refused attempts are logged sparingly** and logs are deleted after 90 days (refusals) or 12
  months (role changes). (D24)
- **No early start for one league**: the role and invitation screens go live with everything else.
  (Q26)
- **Reading a team's roster on match day stays as today** until the roster rules switch on with
  the rest; closing it earlier could lock out people who check passes at the field. (Q27)
- **The league admins confirmed** no player logins, transfers approved by each side, and separate
  youth leagues. (D25–D27, Q19)

## Decisions for Chris

The first three block the next steps. Each has a recommendation; the technical plan is written
against it.

| Question | When | Recommendation | What it means |
|---|---|---|---|
| **1. Who gets which role on day one?** *Decided (D7)* | Before roles are handed out (stage 2) | Propose each person's role from what they did so far (which leagues' gamedays they created, which team account they used). Chris and each league confirm the list. Today's "staff" users do not automatically become System-Admins. | About one review per league. Some people will have fewer rights than today because they only keep their own league. That is intended and listed so nobody is surprised. |
| **2. Which league does a team belong to?** *Decided (D2)* | Before leagues are separated (stage 3) | The league it plays in that season. No fixed "home league" for now. | A new team must be put into a league for the current season when it is created. Teams listed twice for the same league and season are cleaned up first. |
| **3. What stays public?** *Decided (D3)* | Before the groundwork is finished (stage 1) | Everything fans see today stays public without login: schedules, results, standings, live ticker, game progress, widgets, the public data feed. | Embeds and search results keep working. Only internal data (drafts, rosters, pass checks, referees' personal data, private templates) is fenced off. |
| 4. Do features that span leagues stay? *Decided (D4)* | Before standings and pass check are separated | Yes, each listed explicitly. | National and combined standings keep showing published data to everyone. |
| 5. May the platform admin see all leagues at once? *Decided (D5)* | Before editing follows roles (stage 4) | They may step into any league; everything they change is logged; their cross-league view is the technical admin. Keep platform admins few. | A stolen platform-admin login is still serious; the protection is few such accounts and a full trail of their changes. |
| 6. Clean up duplicate league entries first? *Decided (D8)* | Before roles are handed out | Yes; the check already exists. | No visible change; prevents a team from having two responsible leagues. |
| 7. Change hosting or database? *Decided (D9)* | Confirm only | No. | No migration project, no extra hosting cost. |

## What users notice, when

**First everything is built, switched off; then everything is switched on in one step.** While the
new rules are being built, every league keeps working exactly as today. There is no test league, so
there is no pilot: after a pre-season rehearsal on the test system (D55), every league moves over on the same day. If
something goes wrong in one league or one area, only that part is switched back. (Decided with
Chris, D33.) No league starts
early, not even with the role and invitation screens (Q26, decided 2026-12-08).

| Step | What happens | Who notices | Communication |
|---|---|---|---|
| Build | All building blocks go in, switched off for every league. Only three security holes are closed at once (unpublished gamedays visible to anyone, open team-list edits, gameday creation by anyone with a login). | Nobody, except that drafts are no longer public | — |
| Prepare, every league | Each league's role list is confirmed and loaded; its admin invites team managers and scorekeepers. | League admins and team managers | Invitation links |
| Rehearsal (D55) | Before the season, on the test system with a copy of the real data, the new rules run beside the old ones for every league and role through scripted gameday flows, and every difference is logged; then a dress rehearsal with the new rules deciding. Repeated until nothing would wrongly open up. | Nobody | — |
| Go-live | Every league and every area at once, on a weekday before the season's first gameday, which runs with the team on standby (D55): gamedays and results, people and league settings, scoring at the field, rosters and pass checks, referees, templates, internal data. | League admins, team managers, scorekeepers, referees | Note to all league admins a week before |
| Team accounts off, per league | Shared team accounts stop working, between seasons, once every team of that league has a personal team manager. | Team managers | Notice before the date |
| Afterwards | The old "staff" rules are removed; security review; load test with three leagues including a youth league. | Nobody | — |

**Effort.** The technical plan (v2) has 55 small, separately reviewed steps plus the go-live switch; the v1 estimate was 23
to 34 engineer-weeks for 55 steps, so v2 should land at or below that: roughly six to nine months for one developer, plus review time. Stages 1 and 2 can
start now. To land the visible stages before the 2027 season, the first three decisions are needed
soon.

## Questions for the league admins

1. **Who enters scores at the field?** *Decided 2026-12-06: the officiating team's team managers
   and scorekeepers, the referees signed up for the gameday and the league admin.* Correcting a
   result afterwards stays with the league admin.
2. **What is the *offd* account for?** *Decided 2026-12-06: the officials department gets its own
   platform-wide role, "officials coordinator", for referee names, license checks and the Moodle
   report only.* It may see referee names in every league. Should it become a
   league admin in all leagues, or a referee with extra visibility?
3. **Should players log in at all?** *Confirmed by Chris and the league admins (D25): not in this project; the role exists, but
   there are no player invitations or screens yet.* The Spieler role lets players see their own
   roster. If nobody needs this soon, the role can come later.
4. **Who approves transfers between leagues?** *Confirmed by Chris and the league admins (D26): each side by its team manager or
   its league's admin.* Some leagues may want their admin to approve every transfer.
   **The owner amended this on 2026-12-16:** only the league admin approves (the receiving team manager may still reject).
5. **Are youth leagues separate leagues?** *Confirmed by Chris and the league admins (D27): yes.* If yes, they get their own admins. If they are run by the
   adult league's admins, those admins get a role in both.

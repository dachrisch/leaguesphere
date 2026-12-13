# Multi-tenant RBAC: regression check of today's functions

| | |
|---|---|
| **Status** | **Applied 2026-12-08.** Chris decided every §1 row as proposed (D35–D42 in the requirements' decision log); §2 and §3 are in the plan's PR rows (R0-3, R0-5, R1-3, R2-4, R2-5, R3-2…R3-9, R4-3, R6-3), new requirements R71–R73. §5 lists ten pre-go-live data checks, each with its query or source; it still needs the prod answers |
| **Date** | 2026-12-08 |
| **Checks** | [Implementation plan v2](./2026-12-01-multi-tenant-rbac-implementation-plan.md) at `a25956185`, with the [requirements](./2026-11-27-multi-tenant-rbac-requirements-and-plan.md) §3.4 matrix and decision log, and the [business design](./2026-12-01-multi-tenant-rbac-business-design.md) |
| **Against** | `origin/master` `2e67a21d2`. Every break listed below was checked in that code |

## Question and method

The question is whether the redesign stops something that works today. That means someone who uses
a function today loses it at go-live or at R7-2, and no decision says so.

Four read-only audits covered every authorization or identity check in the code:

- `permission_classes`, including the DRF default `IsAuthenticatedOrReadOnly`;
- `is_staff` and `is_superuser` in Python, templates and the frontend;
- `test_func` and `login_required`;
- author checks and `username == Team.name` or association checks;
- `UserPermissions` and `check_teammanager`;
- the Moodle session, name masking and ETag/caching.

The four audits were:

1. gamedays, scoring, scorecards and public reads;
2. passcheck, teammanager, rosters and transfers;
3. officials and referees;
4. the designer, admin, matchreport, dbaccess, home, chat, templates and the SPAs.

For each function they recorded who can use it today, which PR or area takes it over, and who can
use it after go-live. Each function is then classed as one of:

- **kept**;
- **narrowed on purpose**, citing the decision that says so;
- **broken**: lost with no decision, not mapped by the plan, or the needed grant is not seeded by D7.

**When a break hits.** Under D7, `is_staff` stays unchanged until R7-2. A site that keeps a raw
`is_staff` check therefore still works for today's staff at go-live. It breaks for league admins who
are invited without `is_staff`, and for everyone once R7-2 lands. Sites that go through `decide()`
change at go-live.

## Result

- **Kept:** the public surface works as before: snapshot, liveticker, league table, game feed,
  schedules and embeds. So do match-day scoring by the officiating team's account, the
  "Spiel starten" crew write, offline replay and referee self-service.
- **Must be fixed:** 7 breaks need a decision (§1), and about 30 gaps can be fixed in the plan
  without one (§2, §3). The biggest single break is the **match-day pass check** (§1.1).

## 1. Breaks that need a decision

Each row has a proposal that keeps today's behaviour, and an alternative. **All decided as proposed on 2026-12-08:** 1.1 → D35, 1.2 → D36, 1.3 → D37, 1.4 → D38, 1.5 → D39, 1.6 → D40, 1.7 → D41, and the side risk on team accounts' `people.manage` → D42.

| # | What works today | What the plan does | Proposal | Alternative |
|---|---|---|---|---|
| 1.1 | **The officiating team's account runs the match-day pass check.** It lists the games it officiates (`passcheck_service.py:35-58`), reads both rosters and submits the check (`:381`) | §3.4: only a signed-up referee, the LA and `SYSTEM_ADMIN` may submit; TM and `SCOREKEEPER` get "–" | New action **`passcheck.run`** on the games a team officiates, for that team's TM and `SCOREKEEPER`. This mirrors `game.score` (R65). The passcheck SPA also needs a games list for signed-up referees (`games.ts` keys on the username) | Require a referee signup at every gameday before go-live |
| 1.2 | **A gameday's author edits, publishes and fixes their own gameday** (`gamedays/permissions.py:21,54`: staff or `obj.author == user`), including the designer state, auto-assign, result edits and gamelog undo | §3.4 has no "own gameday" cell; only LA and `SYSTEM_ADMIN` may edit | An **"own gameday"** rule: the author keeps `gameday.edit` on gamedays they created (R8 already treats the author as an ownership input) | Make every author an LA through the CSV. That over-grants, `people.manage` included |
| 1.3 | **A team account sees its own team's officials by full name** (`officials/views.py:158,195,288-289,639`; `serializers.py:414`; `gamedays_hooks.py:18-25`) | §3.4: TM sees masked names; no decision says so | TM sees its **own team's** officials unmasked | Record it as an intended narrowing |
| 1.4 | **An association account sees officials unmasked, with Moodle e-mails** (`officials/views.py:674-719`, `username == abbr`; `serializers.py:108`) | No role, no seed source; R7 forbids username identity | Grant those people `OFFICIALS_COORDINATOR` (D13) | Drop the function |
| 1.5 | **Staff share designer templates with an association or globally** (`serializers.py:238`, `template_actions.py:169`) | No association role (D1); sharing levels undefined | GLOBAL = `SYSTEM_ADMIN`; ASSOCIATION = the LA of a league in that association | GLOBAL and ASSOCIATION for `SYSTEM_ADMIN` only |
| 1.6 | **Staff create, rename and set the logo of teams** (only in the Django admin, `gamedays/admin.py:34`) | Not in `/league-admin/` (D22); the business design says LAs run "teams" | Action **`team.manage`** for the LA (create and edit teams that are, or will be, in their league's SLT), as a `/league-admin/` registration | `SYSTEM_ADMIN` only; LAs ask the platform |
| 1.7 | **A personal account linked by `UserProfile.team` without a "Teammanager" row** gets the team home page, the chat team scope and association templates (`home_service.py:130-155`, `chat_agent/data_access.py:104`, `views_templates.py:110-125`) | R3-9 takes the team from the TM grant only; D7 does not seed these users | Keep the profile team as a **read-only** fallback until R7, and list these users in the CSV review | Drop it; they see the guest page |

## 2. Gaps the plan can close without a decision (keeps today's behaviour)

| PR | Gap (today → after go-live) | Fix |
|---|---|---|
| R0-3 | `/api/snapshot/?status=DRAFT` returns drafts to anonymous users (`snapshot.py:216-219`). `GamedayGameDetailView`, `/api/game/<id>/feed` and the liveticker are not in the route list | Add them to R0-3 and D29 |
| R0-5 | The D28 "team check" built as `PermissionHelper(pk)` compares against the **roster's** team, so it would lock out the officiating account | Test the caller's team (playing or officiating) against the gameday |
| R1-3 | Does `game.score` follow D32's "current league only"? A team officiating in another league (youth, D27) or without a current SLT row would be refused | `game.score` matches `officiating_team(game) == grant.team` in any league; the R2 exit checks that every team officiating a game this season holds a TM grant |
| R3-2 | `migration_plan` and the designer migrate button (`gameday_views.py:270-280`, `views.py:204`) are mapped nowhere | Add to R3-2 under `gameday.edit` |
| R3-3 | Season rollover list and update (`season_rollover_views.py:40,76`) are not mapped. Copy (`:174`, `copy_league_teams` for all leagues) and setup list every league | Copy and setup per league for the LA; list/update per league; whole-season copy `SYSTEM_ADMIN` |
| R3-4 | Match-day writes by staff and gameday authors who fix a game in a league where they authored nothing; gamelog DELETE by the entry's own recorder (`game_views.py:315-342`) | Seed sources in §3; keep "delete own entry" for the recorder within `game.score` |
| R3-4 | `scorecard_v2/views.py:47` is `LoginRequiredMixin`, so a Moodle-only referee cannot open the scorecard (D30 unreachable); the v1 game picker keys on the username (`SelectGame.jsx:24`) | Admit the official actor on the scorecard page; the picker lists games by grant or signup |
| R3-4 | `officials/api/views.py:33,51,105,174` (crew picker, crew positions) are `IsAuthenticated`, needed for "Spiel starten" and unmasked for every login | `CanPermission` with the official actor; names masked per R38 |
| R3-4 | Resetting a game to "Geplant" also releases the device lock, but only in the Django admin (`admin.py:145-158,188`); LAs lose it | Release the lock in the status service when a game goes back to Geplant |
| R3-5 | Partner teams' (`TeamRelationship`) rosters are read and rewritten inside the pass check (`passcheck_service.py:214-271,381-393`) with no rule | Predicate: a pass check on gameday G may read and write the `additional_teams` of a team playing on G |
| R3-5 | Date exemption (`:178-183`): staff may check any date | LA and `SYSTEM_ADMIN` exempt |
| R3-5 | An LA without a team gets "Ihr spielt heute nicht" (`:38`) | LA sees their league's games |
| R3-5 | Completion status counts checks submitted by the team account itself (`passcheck_service.py:355-375`) | Count per checked team, whoever submitted |
| R3-5 | Transfers per side (D26): one `status`/`approved_by` and no receiving-side view; a team account can POST `approved` itself today | Per-side approval columns, a receiving-side view, an approver for teams without SLT; close the self-approve hole in R0-5 |
| R3-6 | The officials import has no league (`import_views.py:155-200`; external rows have no league), so "LA of the target league" cannot be evaluated | Import is `officials.manage` (OC, `SYSTEM_ADMIN`) |
| R3-6 | Manual internal/external entry (`officials/views.py:425,475,489,499`) and staff-on-behalf edits, claims and unassign (`selfservice/policy.py`, `assignment.py:148-152`) are unmapped | `officials.manage`; `GameOfficial` rows also by `game.assign_officials` |
| R3-6 | The remember-me cookie is restored only in the self-service views; R1-7 deliberately does not | R3-6's gate calls `restore_moodle_session` before `decide()`; test cookie-only referees |
| R3-7 | Statistics names (`officials/views.py:96,108`) still decide by `is_staff` | Add to R3-7 (OC sees unmasked) |
| R3-8 | `ScheduleTemplate` has no `league` FK, so `decide()` cannot place a template | Nullable `league` FK with a backfill from `TemplateApplication` (R2); templates without a league follow the platform `misc` row |
| R3-8 | Designer mock-team creation (`views_templates.py:342,382`) has no action | Own action, `SYSTEM_ADMIN` |
| R3-9 | Matchreport detail returns 403 for non-staff (`matchreport/views.py:119`); its pass-check tables and actions (`:130-150`) are not in R3-9; the list covers every league (`:65`) | Add the lines; scope the list to the actor's leagues |
| R3-9 | Journey data APIs (`journey/views.py:59,99,139,146`) stay on `is_staff` while the page goes through `can()` | Add to R3-9 |
| R3-9 | Home "Saisons" link (`home_service.py:116,173`), chat help filter (`help_tools.py:75`), the staff home context's newest gameday across all leagues, drafts included | Add to R3-9 |
| R4-3 | `/league-admin/` (D22) lacks `LeagueGroup` (`league_table/admin.py:17`), `TeamRelationship` (`passcheck/admin.py:13`, with D31's guard), the `LeagueRulesetTieBreak` inline and the pass-number fix that `passcheck/forms.py:89-96` sends to the league office | Register them for the LA |
| R4-3 | "Clear cache" (`league_manager/views.py:160-169`) refreshes the 24 h officials-list cache (`officials/views.py:198`); new LAs lack it | Invalidate the cache on `GameOfficial` save |
| R6-3 | Staff-only UI sites are not listed: Orga menu, schedule buttons, ID columns (`gamedays/menu.py:19,35`, `gameday_detail.html:18,48,145`, `gameday_list.html:16`, `league_table.html:51,141`), the officials menu (`officials/menu.py:31`, superuser) and a `/league-admin/` entry | List them in R6-3; the `/league-admin/` entry itself is R4-3's (D57) |
| R2-5/R43 | Seeded people who legacy denies (UP-TMs, authors as LA, referees by D30) show as **widening** in the shadow rehearsal (D55) | Declare these grants as intended widenings on the reviewed list |
| Seeds | Demo seeds create staff users and a team account without grants or rollout rows | Seeds write grants and rollout rows |

## 3. Gaps in the D7 seed (who would get no grant)

D7 proposes grants from `Gameday.author`, team accounts, "Teammanager" rows and `offd`. These
people do the work today and are not covered:

- staff who score, fix logs or correct results in a league where they authored nothing: add
  `TeamLog.author` and `GameEvent.author` per league;
- staff who maintain rosters or approve transfers: add `PlayerlistTransfer.approved_by` and
  `PasscheckVerification.user`;
- staff who run the license check, the Moodle report or the import besides `offd`: they become
  `OFFICIALS_COORDINATOR`; name them from the reviewed CSV, because no row or log records the actor
  (§5.1);
- referees with a personal Django login who score today without a Moodle session: no
  `Official.user` link exists; propose links from the R2-3 identity audit, or require linking
  before go-live;
- every `is_staff` user gets an explicit verdict in each league's CSV, and user 1 is dropped
  (`Gameday.author` defaults to pk 1);
- dbaccess approvers must be among the named `SYSTEM_ADMIN`s.

## 4. Narrowed on purpose (confirmed against a decision)

- Django admin to `SYSTEM_ADMIN` (D14, R69).
- Gameday create, edit, publish and HTML views to LA (R3-2, D7, D15).
- Device-lock release to the game's LA (R39).
- A playing team scoring its own game (R65, D18).
- A referee assigned but not signed up (D30).
- Drafts on every read route (D29).
- Roster pages and open transfers by grant (D12).
- License check and Moodle report to OC (D13).
- dbaccess, OpenAPI docs and `/api/auth/register` to `SYSTEM_ADMIN` (R46, D20).
- Roster GET (Q27, decided 2026-12-08: stays open until R3-5/R5-2, a known gap).

## 5. Data checks before go-live (prod, read-only)

These are pre-checks B1–B8 and D1–D4 in [plan §2.2](./2026-12-01-multi-tenant-rbac-implementation-plan.md#22-pre-checks), with the queries (`q1`–`q7`). Five corrections came out of the review of this section:

- who ran the officials import, license check, Moodle report or matchreport is **not recorded**: no
  row stores the actor and access logs carry no username. §2.2's B4 and B6 place every `is_staff`
  user by verdict instead, which answers the same question without a log.
- "active teams" and "association accounts" now use the definitions the code already has: a
  `Gameresult` in the latest season (`q1`) and `username == Association.abbr`
  (`officials/views.py:719`, `q4`).
- four checks the new decisions need were missing and are now in §2.2: team accounts (B6, D42),
  template owners (B8, D39), dbaccess approvers (D4, D20), and who creates teams today (D40) —
  which is **not collectable**, because `Team` has no `created_by`.
- the profile check also counts profiles with **no user** (`q4_orphans`, nothing can be seeded for
  them) and gives the per-team split of unlinked profiles (`q4_split`) for the CSV review. The gap
  E1's "every team has a personal TM" closes is **not** that split — a team with no `UserProfile`
  at all never appears in it — but `q4_no_tm`, built from `Team`. "Association account" keeps the
  code's test; team accounts of a team with an association stay team accounts (D42), and Moodle
  association officials have no Django user (they act as an actor with an `official_id` and no
  `user`, D16).
- the authorship check maps transfers to a league through `SeasonLeagueTeam` of the **named season**
  (`q3`), and it must run **after B2's verdicts** (a destination team with no SLT row is silently
  dropped by the inner join) and **before R3-4 merges**: R3-4 makes `TeamLog.author` `SET_NULL`,
  so after that, deleted users take their scoring history with them.

**Side risks found:**

- A team account seeded as `TEAM_MANAGER` holds the team-scope `people.manage`, so anyone with
  the shared password can hand out co-TM and `SCOREKEEPER` grants until R4-4. Proposal: seed
  team accounts without `people.manage`.
- `editteam` lets a TM rename `Team.name`, which breaks the username link before the seed runs.

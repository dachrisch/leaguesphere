# [0031] RBAC grant model: presets, single actions and derived roles

## Status

**Accepted 2026-12-08** as a stub (plan row R0-1). Decisions D11, D13, D17, D18 and D19
were taken by Chris on 2026-12-06 and are recorded in the requirements' decision log
(`docs/topics/planning/current/2026-11-27-multi-tenant-rbac-requirements-and-plan.md`).
The kernel that implements them lands in R1-2 (tables, action catalogue) and R1-3
(`can()`); this ADR is completed there with the final model and table names.
Tracking issue: #2594.

## Context

The thesis behind the multi-tenant RBAC work (§4.1) names five roles:
`SYSTEM_ADMIN`, `LEAGUE_ADMIN`, `TEAM_MANAGER`, `REFEREE`, `PLAYER`. Storing all five as
role rows does not fit LeagueSphere:

- Referees are not Django users. They sign in through Moodle (`officials/identity.py`),
  so a stored role row cannot represent them.
- Players have no login in this plan (D25). A stored `PLAYER` row would duplicate a
  `Person.user` link and drift from it.
- Fixed roles get rigid. Every exception, such as a volunteer who only scores games,
  would need a new role.
- Granting only single actions makes every person 15 or more rows that do not follow new
  features, and the audit log becomes unreadable.

Requirement R32 says that a change to the role set is recorded in an ADR. This is that
ADR.

## Decision

### Grants are presets or single actions (D17)

A grant row holds either a named **preset** or **one single action**, always with a scope:
`sys`, `league:<id>`, `club:<id>`, `team:<id>` or `association:<id>`.

| Preset | Scope | Holds |
|---|---|---|
| `SYSTEM_ADMIN` | `sys` | Every action, platform actions (league creation, seeds, `dbaccess`), the Django admin |
| `LEAGUE_ADMIN` | `league` | Every league action in that league, including `people.manage` and `club.manage` |
| `CLUB_MANAGER` | `club` | The club profile, its referees (`officials.read_unmasked` for the club's teams), its history (`club.manage`), its roles (`people.manage`), and the team actions (`roster.*`, `transfer.approve`, `passcheck.*`, `game.score`, `game.assign_officials`, `officials.read_unmasked`, `people.manage`) for the club's own teams **and every SG team the club co-owns**, for that club only (club scope added #3264; SG reach added #3243) |
| `TEAM_MANAGER` | `team` | The team's roster, transfers (own side), pass check and scoring when the team officiates, co-managers and scorekeepers |
| `SCOREKEEPER` | `team` | `game.score` on games its team officiates, nothing else (D18) |
| `OFFICIALS_COORDINATOR` | `sys` | `officials.manage`: licence check, Moodle report, unmasked official names across leagues, officials import (D13) |
| `ASSOCIATION_MANAGER` | `association` | `flagfun.manage`: manages Flag & Fun tournament registrations of the association's teams; `TEAM_MANAGER`/`TEAM_ACCOUNT` carry `flagfun.register` for their own team (#3134) |

Presets are defined in code. Changing a preset changes it for everyone who holds it. The
UI offers presets first and single actions for exceptions.

### Derived roles (D11)

`REFEREE` and `PLAYER` are not stored:

- `REFEREE`: the actor has an acting official (Moodle session) or an `Official.user` link.
  Their rights on a gameday come from the gameday signup (D30), bounded by the signup
  window (D43).
- `PLAYER`: a `Person.user` link. Players read their own data only; there are no player
  logins in this plan (D25).

The five thesis roles stay the vocabulary. Only their storage changes.

### Delegation instead of a grant matrix (D17, R66)

- A grantor may grant a preset or action in a scope only if they hold every action in it
  in a covering scope, plus `people.manage` there.
- Nobody grants to themselves.
- `LEAGUE_ADMIN` is granted only by `SYSTEM_ADMIN` or a league admin of the same league.
- A league admin may grant `CLUB_MANAGER` on a club whose team plays in that league:
  the league grant covers the club's current leagues (D32), and the ordinary
  delegation rule still requires every action of the preset plus `people.manage`
  in that covering scope. A club manager may appoint a co-manager for the same
  club, never for another club. The club-scoped grant covers the club's own teams and
  the SG teams the club co-owns (#3243), so a member club manager may also grant team
  roles on its SG team while every action of the preset remains required.
- `OFFICIALS_COORDINATOR` is granted only by `SYSTEM_ADMIN`.
- `ASSOCIATION_MANAGER` is granted only by `SYSTEM_ADMIN`; its grant/revoke
  needs `people.manage` in the association scope, which only a platform grant or
  an association-scoped `people.manage` grant covers. `people.manage` is
  grantable at association scope so an association can manage its own roles.
- The last holder of `people.manage` in a league, club or association cannot be
  removed.
- Every grant and revoke is audited.

### The kernel is object-bound (D19)

`grants_for(actor)` loads the actor's grants in one cached query. Each rule matches a
grant's scope against the object (`team_of`, `club_of`, `league_of`, `officiating_team`,
the gameday signup). A team manager of team X is denied on team Y in the same league;
a club manager of club X is denied on club Y and on unrelated leagues. The club's
reach includes its own teams and the SG teams the club co-owns (#3243); SG membership
never merges member clubs into one Verein for §59. An association grant reaches the
association itself and association-owned rows (`association_id`, e.g. a Flag & Fun
registration) for `flagfun.manage`; it is not league-scoped and cannot grant team
rights. `TEAM_MANAGER` and `TEAM_ACCOUNT` register their own team for Flag & Fun
(`flagfun.register`), while `LEAGUE_ADMIN` deliberately does not hold it.

### Scorekeeping (D18)

`game.score` is allowed for:

- the officiating team's `TEAM_MANAGER`s and `SCOREKEEPER`s;
- the `TEAM_MANAGER`s and `SCOREKEEPER`s of every team playing on that gameday, because teams
  swap games at the field (D46);
- officials signed up for the game's gameday with a licence valid on that date (D30, D43, D47);
- the game's `LEAGUE_ADMIN`.

Once a game is `beendet`, only its `LEAGUE_ADMIN` and `SYSTEM_ADMIN` may change it (D46).

## Consequences

- The role set in R32 deviates from the thesis in storage only. A new role or preset
  needs an update to the requirements' role matrix and to this ADR, not a one-off group
  name.
- The officials department's `username == "offd"` checks and the association-account
  username check go away; those accounts get `OFFICIALS_COORDINATOR` (D13, D38).
- A single action can be granted for an exception without inventing a role, and the
  audit stays readable because most grants are presets.
- R1-2 and R1-3 fill in the table and model names. Until the areas are switched *on*
  (D33), every check goes through `decide()` and the old rule still answers.

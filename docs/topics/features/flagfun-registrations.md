# Flag & Fun tournament registrations

**Status:** Implemented

Teams register their team for Flag & Fun tournaments outside AFVD play
directly in LeagueSphere. The feature replaces the previous Google Form for
these tournaments: a team manager (or a shared team account) submits the
tournament name, dates, a contact and optional additional teams and referees,
and the team's Landesverband Flag & Fun gets an overview of the registrations
for its teams.

Registrations are **purely informational**. Submitting one does not mean the
team takes part in the tournament, and it creates no `Gameday`, `Game`,
`OfficialExternalGames` or `Team` row. Participation is still agreed with the
tournament organiser outside LeagueSphere. There is no officials-only
submission in this iteration: a registration always starts from a team that
holds `flagfun.register`, and known officials can only be added as additional
referees on it.

League admins are deliberately excluded: they hold neither `flagfun.register`
nor `flagfun.manage`, so they cannot create, edit or withdraw registrations and
cannot open an association overview.

## What it changes

- **`/flagfun/`**: a signed-in overview (also the **Team → Flag & Fun** menu
  entry) showing active registrations of teams the actor may register for and
  registrations the actor submitted, with **Bearbeiten** and **Zurückziehen**
  where allowed, a **Team anmelden** button, and **Verbandsübersichten** links
  for associations the actor manages.
- **Create (`/flagfun/new/?team=<id>`)**: a form for a manageable public team
  (dummy placeholder teams are hidden). The team dashboard's **Team anmelden**
  link and the team overview's **Flag & Fun** button lead here. A team with an
  association shows it read-only; only a team without one shows an association
  selector, which is then required.
- **Edit (`/flagfun/<pk>/edit/`)**: edits the event fields and replaces the
  additional team/referee rows when their form fields are posted; team and
  association are read-only and never change. A withdrawn registration cannot
  be edited.
- **Withdraw (`/flagfun/<pk>/withdraw/`)**: POST-only soft withdraw. The row
  stays for the association's records (`withdrawn_at`, `withdrawn_by`), but
  active reads and tournament name suggestions ignore it. A `next` redirect is
  followed only when it is a safe local URL.
- **Association overview (`/flagfun/association/<pk>/`)**:
  `flagfun.manage` on the association (missing association is a 404, an
  unauthorised actor a 403). Lists only that association's active
  registrations with submitter contact, comment, additional teams and
  additional referees, plus edit/withdraw actions.
- **Team autocomplete (`/flagfun/autocomplete/teams/`)**: signed-in JSON search
  (`q` or `term`, up to 20 public non-dummy teams) for the additional-team
  inputs. The tournament-name input suggests existing active tournament names,
  recently used and frequent first.
- **Public team dashboard**: shows the team's active registrations (tournament
  name, dates, **International** badge) to everyone, without contact, comment,
  additional rows, creator or withdrawn entries. **Team anmelden** appears only
  for an actor who holds `flagfun.register` on the team.
- **Team overview (`/teammanager/`)**: a **Flag & Fun** button links to
  `/flagfun/`.

## Fields and behaviour

`FlagFunRegistration` (`gamedays/models/flagfun.py`):

- `team` (`PROTECT`), `association` (`PROTECT`) — both stored at creation;
  later team moves do not re-home a registration.
- `tournament_name` (trimmed, max 200), `date_from`, optional `date_to`
  (`date_to >= date_from`, enforced by a check constraint and the service),
  `comment`, `is_international`.
- `contact_user` (nullable, `SET_NULL`) and `contact_name` snapshot: derived
  from the signed-in user as full name if set, otherwise the username — the
  fallback covers shared/team accounts that have no full name.
- `created_by` (nullable, `SET_NULL`), `created_at`, `updated_at`,
  `withdrawn_at`, `withdrawn_by` (nullable, `SET_NULL`).
- `FlagFunRegistrationTeam`: each additional team is either a known public
  `Team` (empty `name`) or a free-text `name` (check constraint XOR). Exact
  case-insensitive matches against a public team's `description`, `name` or
  `display_name` resolve to the known team, anything else stays free text.
  Names are trimmed and capped at 255 characters; the primary team and
  duplicates (including duplicate additional teams) are refused.
- `FlagFunRegistrationReferee`: each additional referee is either a known
  `Official` id with a name snapshot (`official_id`, no cross-app FK) or a
  free-text `name`. The form takes exactly one of the known-person dropdown
  (fed by the `officials` hook `flagfun_official_options`) or free text; on
  edit, a stored known official that the hook no longer lists keeps a fallback
  option so the row is not silently lost.

### Association derivation

`Team.association` is the source of truth. When the team has an association it
is stored on the registration and a mismatched `association` argument is
rejected; the form ignores any posted association for such a team. Only a team
with no association requires a saved `Association` to be chosen. Because the
association is fixed at creation, a later association change on the team does
not move old registrations.

## Permissions

| Visitor | `/flagfun/` list | Create | Edit / withdraw | Association overview | Public team dashboard |
| --- | --- | --- | --- | --- | --- |
| Anonymous | → login | → login | → login | → login | active registrations (no private fields) |
| Signed-in without a grant | own submitted only (normally none) | 403 | own submitted (`created_by`) only | 403 | active registrations |
| Team manager / team account (`flagfun.register` on the team) | active registrations of manageable teams + own submitted | own public team(s) only | own submitted registrations only | 403 | active registrations; **Team anmelden** |
| Submitter (`created_by`) | own submitted active registrations | needs `flagfun.register` | own submitted registrations | 403 unless also `flagfun.manage` | active registrations |
| Association manager (`ASSOCIATION_MANAGER` / `flagfun.manage` on the association) | own submitted + association overview links | 403 unless also `flagfun.register` | any active registration of its stored association | its association only (200) | active registrations |
| System admin (`SYSTEM_ADMIN`) | all public-team active registrations + any association links | any public team | any active registration | any association | active registrations; **Team anmelden** |
| League admin (`LEAGUE_ADMIN`) | own submitted only (normally none) | 403 | 403 | 403 | active registrations |

Notes:

- Edit and withdraw require the actor to be the submitter (`created_by`) or to
  hold `flagfun.manage` on the registration's association. Another team
  manager of the same team cannot edit or withdraw a registration somebody else
  submitted.
- Every write re-checks the target server-side; a posted team that is not in
  the actor's manageable teams is refused with 403, and the service also
  re-evaluates permission and association on write.
- The association scope (`association:<id>`) is a role scope for Flag & Fun
  management, not a tenant or league filter. `flagfun.register` is
  team-scoped and held by `TEAM_MANAGER` and `TEAM_ACCOUNT` (deliberately not
  by `LEAGUE_ADMIN`, and `CLUB_MANAGER` cannot list the team-only action).
  `ASSOCIATION_MANAGER` ("Landesverband Flag & Fun") holds `flagfun.manage`
  and is granted/revoked only by a `SYSTEM_ADMIN`; an association-scoped
  `people.manage` holder can manage single actions on the association roles
  page at `/access/people/association/<pk>/` (no invitations, join links or
  access requests there; the last `people.manage` holder of an association
  cannot be removed).

## Analytics, privacy and retention

Registration writes are instrumented server-side (never from browser
templates) into the append-only `FlagFunEvent` table:

- **Captured:** `created`, `edited` and `withdrawn` success events with a
  whitelisted metadata blob: `association_id`, `team_id`, `is_international`,
  `lead_days` (`date_from - created_at.date`), known/free-text counts for
  additional teams and referees, `actor_role` (`team` / `association` /
  `admin`), `name_kind` (`new` / `exact_existing` / `variant_existing`; exact
  ignores surrounding whitespace and case, variant matches only alongside
  punctuation differences) and, on edit, `changed_fields`. The model and
  aggregation also support `blocked` outcomes with whitelisted reason codes;
  the current write paths record success events.
- **Privacy:** events carry no registration FK, and never store names,
  tournament names, comments, contact data, passwords or tokens. The sanitizer
  drops anything outside the numeric/boolean/enum whitelist. Events survive
  registration deletions.
- **Best effort:** an analytics insert failure is logged but never fails the
  user action.
- **Journey API:** `GET /api/journey/flagfun-registration-stats/` is gated by
  `analytics.read` with the staff legacy fallback. It accepts `days=7,30,90`
  (any subset; invalid values return 400) and returns zero-filled windows plus
  the public (non-dummy) team denominator: created/edited/withdrawn/blocked
  counts, distinct teams and submitters, withdrawal rate, adoption (teams with
  a created event vs eligible public teams), name kinds and variant/new rates,
  free-text share for additional teams/referees, lead-time average/median, and
  a per-association breakdown (association id, abbr, name, counts and
  withdrawal rate) in a flat query count. It never returns tournament, team,
  contact, comment or free-text names.
- **Dashboard:** the Journey Dashboard renders a **Flag & Fun Registrations**
  section (`FlagFunMetrics.tsx`) with 7/30/90-day tabs, gauges for eligible
  teams, adoption and withdrawal rate, cards for created/edited, withdrawn,
  withdrawal rate, adoption, name quality, free-text share, lead time and
  blocked attempts, a per-association table and an honest empty state until
  data exists; there are no per-team or per-person rankings.
- **Retention:** `manage.py purge_old_flagfun_events` deletes `FlagFunEvent`
  rows older than 400 days by default (dry-run unless `--execute`, `--days`
  overrides the window). Withdrawn registrations are kept as records.
- **No backfill:** historical Google Form registrations and actions cannot be
  reconstructed, so event metrics begin with the instrumentation.

## Where the code lives

- `gamedays/models/flagfun.py`, `gamedays/migrations/0067_flagfunregistration_flagfunregistrationreferee_and_more.py`
  — models, constraints, indexes and admin registration (`gamedays/admin.py`).
- `gamedays/service/flagfun_service.py` — permissions, validation, transactional
  create/update/withdraw, name normalisation and read helpers.
- `gamedays/service/flagfun_events.py` — metadata whitelist, event capture and
  registration metadata builder.
- `gamedays/management/commands/purge_old_flagfun_events.py` — retention command.
- `gamedays/flagfun_forms.py`, `gamedays/flagfun_views.py`,
  `gamedays/templates/gamedays/flagfun/{index,form,association}.html`,
  `gamedays/static/gamedays/js/flagfun.js` — forms, views, templates and the
  dynamic row/autocomplete script.
- `gamedays/service/officials_hooks.py` (`flagfun_official_options` accessor)
  and `officials/service/gamedays_hooks.py` (`flagfun_official_options`
  implementation, registered from `officials` `AppConfig.ready()`).
- `teammanager/team_dashboard.py`, `teammanager/templates/team_dashboard.html`
  and `teammanager/templates/team_overview.html` — public team section and
  overview link.
- `access/actions.py`, `access/policy.py`, `access/models/grant.py`,
  `access/migrations/0012_association_scope.py`, `access/service/roles.py`,
  `access/service/role_queries.py`, `access/service/role_admin.py`,
  `access/views/roles.py`, `access/urls.py` — association scope,
  `flagfun.register`/`flagfun.manage`, `ASSOCIATION_MANAGER` and the
  association roles page.
- `journey/api/flagfun_registration_stats.py`, `journey/urls.py` — aggregate
  stats endpoint.
- `journey_dashboard/src/components/FlagFunMetrics.tsx` (and `.css`) — dashboard
  section.
- `league_manager/help/registry.py`,
  `league_manager/help/content/flagfun-registrations.de.md` — the in-app help
  topic `/help/flagfun-registrations/`.

Tests: `gamedays/tests/test_flagfun_{models,events,service,views}.py`,
`gamedays/tests/test_purge_old_flagfun_events.py`,
`teammanager/tests/test_team_dashboard.py`,
`teammanager/tests/test_team_overview.py`,
`journey/api/tests/test_flagfun_registration_stats.py`,
`officials/tests/test_flagfun_official_options.py`,
`access/tests/test_association_scope.py`,
`journey_dashboard/src/__tests__/FlagFunMetrics.test.tsx`.

## Routes

The Flag & Fun pages are mounted at the site root from
`gamedays/urls.py::flagfun_urlpatterns` via `league_manager/urls.py`:

| Route | Name | Purpose | Who |
| --- | --- | --- | --- |
| `/flagfun/` | `flagfun-index` | overview of manageable / own registrations, register button, association overview links | signed in |
| `/flagfun/new/?team=<id>` | `flagfun-create` | create a registration, optionally prefilled with a team | `flagfun.register` on the team |
| `/flagfun/<pk>/edit/` | `flagfun-edit` | edit an active registration | submitter or `flagfun.manage` |
| `/flagfun/<pk>/withdraw/` | `flagfun-withdraw` | POST-only soft withdraw | submitter or `flagfun.manage` |
| `/flagfun/association/<pk>/` | `flagfun-association` | association manager's overview | `flagfun.manage` on the association |
| `/flagfun/autocomplete/teams/` | `flagfun-autocomplete-teams` | JSON public-team search for additional-team inputs | signed in |
| `/access/people/association/<pk>/` | `access-roles-association` | association roles page (`ASSOCIATION_MANAGER` preset and single actions) | `people.manage` on the association |
| `/api/journey/flagfun-registration-stats/` | `journey-flagfun-registration-stats` | aggregate registration analytics | `analytics.read` (staff legacy fallback) |

The in-app help topic is `/help/flagfun-registrations/`.

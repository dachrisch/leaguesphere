# Implementation Plan: notification center + email

Issue: [#3520](https://github.com/dachrisch/leaguesphere/issues/3520)
Status: Proposed. Revised 2026-12-29 after a design review; where the issue
text and this plan differ, this plan applies (see "Differences from #3520").

## Goal

A signed-in user sees what needs their attention in one place
(`/notifications/`, a bell with one number in the header) and gets an email for
the things that should not wait. Adding a new notification is one catalog
entry, its translations and one function call.

## Decisions

| # | Decision | Why |
|---|---|---|
| D1 | One domain-facing call, `notify()`, and an explicit list of kinds. Domain services call it directly; no signals. | Easy to find, no hidden side effects. |
| D2 | In-app notifications and email deliveries are separate rows. | A league staff mailbox has no `User`. |
| D3 | Each kind declares its default channels in the catalog. | One-line change, one place to look. |
| D4 | In-app is always on. Users switch **email** on or off **per category**. | In-app is the reliable record; a switch per kind would keep growing. |
| D5 | Email uses Django's own `EMAIL_BACKEND`. No backend classes of our own. | Django already has SMTP, console and in-memory backends; an API backend can plug in there later. |
| D6 | Queued email is sent by one worker container, like `fan-push`. Web requests only write rows. | A slow mail provider must not occupy one of the 8 request slots; a host timer would start a full Django process in `app` every minute. |
| D7 | Invitation emails are not notifications. The view sends them directly and tells the admin whether it worked. | The token stays out of the database without special cases, and the link is still on screen if sending fails. |
| D8 | "Who should be told?" has one answer: `holders_of()` behind the `core.authz` port. | Lower layers may not import `access`. |
| D9 | A notification about an open task has a `subject`. When the task is closed, it is marked read for everybody. | Otherwise other approvers keep unread items for finished work. |
| D10 | One number in the header: unread notifications, on the bell. Open access requests stay as a line with a count in the account menu. | One request must not be counted twice. |
| D11 | Links in emails to users go through the notification's own open URL. | Acting from the email also marks it read. |

## Non-goals

- Score, game or liveticker messages (these stay Web Push).
- Live updates of the bell; it changes on page load.
- Per-kind user switches, digests, one-click unsubscribe links.
- Password reset, inbound email, a request-expiry reminder.

## Architecture

```
access / roster / dbaccess / teammanager / gamedays
    │  notify(kind, users=…, emails=…, params=…, url=…, subject=…, actor=…)
    │  resolve(subject)              when the task is closed
    ▼
notifications.service                writes rows in the caller's transaction
    ├── Notification    one per user     → /notifications/ and the bell
    └── EmailDelivery   one per address  → notifications worker → EMAIL_BACKEND

access/views/roles.py  ──  invitation email, sent directly (D7)
```

`notifications` sits **below** `gamedays` and above `core` in `.importlinter`:
it imports only Django and `core`, and every domain app may import it.

## Kinds and channels

| Kind | Category | Told | In-app | Email default |
|---|---|---|---|---|
| `access.request_created` | access | the request's approvers | yes | on |
| `access.request_approved`, `access.request_denied` | access | requester | yes | on |
| `roster.transfer_requested` | roster | league admins | yes | off |
| | | league staff address | – | on |
| `roster.transfer_approved`, `roster.transfer_rejected` | roster | league staff address | – | on |
| `roster.change_requested` | roster | league admins | yes | off |
| | | league staff address | – | on |
| `roster.change_approved`, `roster.change_rejected` | roster | team account | yes | on |
| `dbaccess.request_created` | dbaccess | other users who may approve | yes | on |
| `dbaccess.request_approved`, `dbaccess.request_rejected` | dbaccess | requester | yes | on |
| `team.leave_rename_requested` | team | league admins | yes | on |
| `team.leave_rename_approved`, `team.leave_rename_rejected` | team | requester | yes | on |
| `gameday.team_application_created` | gameday | organisers | yes | off |

Rule for new kinds: email is on when somebody is waiting for the recipient, or
the recipient's own request was decided. It is off for things that can arrive in
bulk, or that already reach the league's staff address.

A league controls its staff address with the existing
`LeagueSeasonConfig.staff_notification_email`; empty means no email.

`notify()` decides per user, in this order: the kind's email default, the user's
choice for the category (if they made one), whether `user.email` is set. An
explicit user choice wins over the default in both directions. Callers never
deal with channels.

## Data model (`notifications/models.py`)

New tables only, so the blue-green rollover is safe.

- **`Notification`**: `user` (CASCADE), `kind`, `params` (JSON), `url`,
  `subject` (blank), `actor` (SET_NULL), `created_at`, `read_at`.
  Indexes: `(user, read_at)`, `(user, -created_at)`, `(subject)`.
- **`EmailDelivery`**: `notification` (nullable, CASCADE), `recipient_email`,
  `kind`, `params`, `url`, `subject`, `status` (`pending`, `sent`, `failed`,
  `skipped`, `recorded`), `attempts`, `available_at`, `locked_at`, `sent_at`,
  `last_error`, `created_at`. Index: `(status, available_at)`.
- **`EmailPreference`**: `user`, `category`, `enabled`; unique
  `(user, category)`. Stores only what a user changed.

The category is read from the catalog, not stored on the rows. `params` holds
IDs and display names, never tokens, passwords or already translated text.

## Service API (`notifications/service.py`)

- **`notify(kind, *, users=(), emails=(), params=None, url="", subject="", actor=None)`**
  - An unknown kind or a missing parameter raises: that is a programming error.
  - Users are de-duplicated by primary key, addresses case-insensitively.
  - Rows are written in the caller's transaction; nothing is sent.
  - With email disabled, deliveries are written as `recorded`.
- **`resolve(subject)`** marks unread notifications with that subject read and
  sets their `pending` deliveries to `skipped`. Call it before the "decided"
  `notify()`, which carries no subject.

Subjects are `<model>:<pk>`, for example `access_request:123`.

## Catalog and texts (`notifications/catalog.py`)

```python
Kind(
    "access.request_created",
    category=ACCESS,
    params=("requester", "right", "scope"),
    email=True,
    title=_("notifications.access_request_created.title"),
    body=_("notifications.access_request_created.body"),
)
```

- The keys are written out, not built from the kind's name, because
  `scripts/update_i18n_catalogs.py` extracts only literal strings. Keys follow
  [ADR 0033](../../architecture/adr/0033-i18n-catalog-keys.md) and live in
  `notifications/locale/`.
- There are no renderer functions per kind. One shared email template (text and
  HTML) shows title, body, a button and a link to the email settings. For a
  staff address, the settings link is left out.
- The same title is the email's subject line.
- **Language:** in-app text is rendered when viewed, in the viewer's language.
  Emails are German for now: the language lives only in a cookie
  ([ADR 0032](../../architecture/adr/0032-i18n-strategy.md)), which the worker
  cannot see. The worker renders inside `translation.override("de")`.
- Roster texts name the player and the team, not the requested values. The four
  request kinds of today's `NotificationService` become `roster.change_requested`
  and the details are on the linked page.
- Absolute links use `core.url_service.UrlService`, as Web Push does.

## Recipients

**`holders_of(action, obj=None, league=None, *, legacy)`**, new in
`core/authz/port.py`, next to `can()` and `decide()`:

- `access` registers the implementation in `AccessConfig.ready()`.
- It follows the rollout mode as `decide()` does. *On*: the active users whose
  grants allow the action at that scope; system admins only if nobody closer
  holds it (the rule `approvers_for()` already uses). *Off* or *shadow*: the
  queryset returned by `legacy`, normally active staff users.
- The number of queries is constant, whatever the number of candidates.

| Event | Lookup |
|---|---|
| Access requests | `access.service.requests.approvers_for()` (exists, stays) |
| Transfers | `holders_of("transfer.approve", league=…)` |
| Roster changes | `holders_of("roster.edit", league=…)`, league level only: team holders cannot decide |
| Team leave/rename | `holders_of("team.manage", league=…)` for each current league of the team |
| Team applications | `holders_of("gameday.edit", gameday)` |
| Database access | `User.objects.with_perm("dbaccess.approve_requests")`; includes superusers |
| Staff address | `NotificationService.recipient_for_season()` (exists, moves) |
| Team account | `User.username == team.name`, as today |

The person who triggered the event is never told about their own request. While a
league's area is *off*, `legacy` can mean every staff user; check the numbers on
stage before switching email on.

## Wiring

`notify()` and the domain write must share a transaction. `ATOMIC_REQUESTS` is
off, so the places marked † need an explicit `transaction.atomic()`.

| App | Where | Call |
|---|---|---|
| access | `requests.file()` | created |
| | `requests.decide()` | resolve + approved/denied |
| | `requests.withdraw()`, `requests.expire()` and the expiry inside `_file()` | resolve |
| roster | `transfer_service`, `pass_number_service` | replace the `NotificationService` calls; resolve on every way out of *pending* |
| dbaccess | `RequestCreateView.form_valid` † | created |
| | `DecideView.post` †, with `select_for_update()` so two clicks cannot decide twice | resolve + approved/rejected (nothing to tell on a self-approval) |
| team | `create_team_leave_rename_request()` † | requested |
| | approve / reject in `team_leave_rename_service` | resolve + approved/rejected |
| gameday | `team_application_service.apply()` † | created. Keep the `IntegrityError` guard around its own savepoint, so a duplicate still becomes `DuplicateApplicationError` |
| | `team_application_service.withdraw()` † | resolve |

`expire()` and the expiry in `_file()` are bulk updates: read the affected keys
first, then resolve them.

`roster.NotificationRecord` is no longer written. The table stays as history and
is not copied into the inbox.

## Invitation email (D7)

In `access/views/roles.py::_invite()`, after the service has committed:

- Send with `EmailMultiAlternatives`, using the link the view already built and
  the shared email template.
- Catch mail errors and show the result on `access/invite_link.html`: "sent to
  …", or "could not be sent, please copy the link". With email disabled the page
  looks as it does today.
- Never log the link or the message body. Log only the invitation's primary key
  and the error class.
- There is no automatic retry. The admin sees the failure at once and can copy
  the link or regenerate it.

## Worker

`manage.py run_notification_worker`, with `--once` and `--limit` like
`run_fan_push_worker`:

- Claim due rows with `locked_at`, take over abandoned claims, back off and stop
  after 5 attempts, as in `liveticker/service/push_sender.py`. Move that claim
  and retry code to `core` and use it from both. If it does not separate cleanly,
  copy it and say so in the PR.
- Retry connection errors, timeouts and temporary SMTP replies (4xx). Permanent
  replies (5xx) fail at once.
- A delivery older than 3 days is `failed`, not sent, so a long outage does not
  end in a flood of old mail.
- With email disabled, the worker turns `pending` rows into `recorded`. This also
  covers stage, where `ls_db_sync` copies production rows every night.
- Prune: read notifications after 180 days, all notifications after 365 days,
  finished deliveries after 90 days. The rows contain names and addresses, so
  this is part of the first version.
- `last_error` and logs contain the reason, never the body or a token.

`manage.py send_test_email <address>` checks the setup. `Notification` and
`EmailDelivery` are read-only in the Django admin.

## User interface

- **`/notifications/`**: own notifications, newest first, 25 per page, unread
  filter, "mark all read" (POST).
- **`/notifications/<pk>/open/`**: marks the item read and redirects. Another
  user's item is a 404. Only relative targets are followed
  (`url_has_allowed_host_and_scheme` with no allowed hosts). A signed-out user
  goes through the login first and then arrives here.
- **`/notifications/settings/`**: one email switch per category, showing the
  effective state. If the account has no email address, the page says so.
- **Header**: a bell with the unread count on desktop and mobile. The avatar
  badge (`#access-badge`) goes away; the account menu keeps the access requests
  line and its count.
- **Count**: cached per user for 60 seconds, as in `access_header`, so most pages
  cost no query. The cache is per process, so the number can lag by a minute.
- **Navigation**: a `menu.py` entry, so the page appears in "Alle Bereiche" and
  the omnisearch ([ADR 0034](../../architecture/adr/0034-navigation-catalogue-and-omnisearch.md)).
- **Scorecard v2** has its own account menu with an avatar badge
  (`AccountMenu.tsx`). Give it the same number and label in the same PR.

## Settings

| Setting | Default | Note |
|---|---|---|
| `NOTIFICATIONS_EMAIL_ENABLED` | `False` | the only switch |
| `EMAIL_BACKEND` | console in dev/demo, in-memory in tests, SMTP in prod | Django's own |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | – | from the environment |
| `EMAIL_TIMEOUT` | `10` | seconds |
| `DEFAULT_FROM_EMAIL` | `LeagueSphere <noreply@leaguesphere.app>` | |
| `NOTIFICATIONS_REPLY_TO` | `info@leaguesphere.app` | |

`prod.py` refuses to start only when email is **enabled** and the host, user,
password or sender is missing.

## Deploy unit (`container/ansible`, `deployed/`)

- **`ls.mail.env`**: new template, rendered next to `ls.env` with the same owner,
  mode and `ls.app.env.ls` tag. The mail secret never goes into `ls.env`, which
  the database container also reads.
- **Switch**: `NOTIFICATIONS_EMAIL_ENABLED={{ app.notifications_email_enabled | default(false) | string | lower }}`.
  It is not derived from the app name, so the first deploy has email off.
- **Compose**: a `notifications` service modelled on `fan-push` (own process, no
  HTTP, healthcheck disabled, never migrates), in production and stage. It and
  `app` read `ls.env` and `ls.mail.env`; `app` needs the credentials for
  invitation emails. No other service gets the file.
- **CI**: `.circleci/continue.yml` and `deployed/test-compose-network.sh` replace
  the literal text `env_file: ls.env`. The list form no longer matches, so update
  both and provide a mail env file for CI in the same PR.
- **Secret**: `leaguesphere.main.email_resend_api_key` in `.vwsecret.yml` and
  `secret_main.yaml`. The Vaultwarden entry must exist before this PR is
  deployed.
- **Tests**: `container/ansible/tests/ls_app_env/` checks that the mail secret is
  not in `ls.env` and that email is off unless the switch is set.
- Update `ls_app/AGENTS.md`.

Turn off click and open tracking at the mail provider: it would rewrite
invitation links.

## Delivery: four stacked PRs

1. **Core**: app, models, `notify()`/`resolve()`, catalog, pages, bell, worker
   command, `EmailPreference`. Also `.importlinter`,
   `scripts/tenancy_matrix.txt`, `access/service/export_league.py`, scope
   mapping, `notifications/AGENTS.md`, and an ADR for the decisions above.
   Keep the avatar badge until PR 2, so no number goes missing in between.
2. **Access and roster**: `holders_of()`, their events, invitation email, and the
   switch from the avatar badge to the bell.
3. **dbaccess, team and gameday** events.
4. **Deploy unit**, with email off.

Switching email on is a separate one-line change after PR 4. Until the worker is
deployed nothing is lost: with email off, deliveries are only recorded.

## Tests

- `notify()`: kind default × user choice × address present × staff address; a
  rollback leaves no rows; duplicate recipients get one notification.
- `resolve()`: other approvers' items become read, their pending email is
  skipped, the requester's result stays unread.
- `holders_of()`: *on*, *shadow* and *off*; escalation to system admins; constant
  query count.
- Every kind: German and English texts exist and use only declared parameters.
- Worker: two workers never send the same row while a claim is fresh, abandoned
  claims are taken over, retry, permanent failure, age limit, disabled mode,
  pruning.
- Views: ownership, external redirect refused, login round trip, CSRF.
- Header: no query on a cached count, one on a cold cache. Adjust the existing
  header tests for the removed avatar badge.
- Events: one test per row of the wiring table, including the rollback cases.
- Invitation: sent, failed and disabled; the token is in neither rows nor logs.
- Database-touching tests assert their query count, as `AGENTS.md` requires.

## Rollout

1. Merge and deploy PRs 1–4 with email off. Check on stage that events create the
   expected items and `recorded` deliveries, and how many people each event
   reaches.
2. Confirm the DNS records and the Vaultwarden entry (servyy-container lane).
3. Set `notifications_email_enabled: true` for production and deploy through
   Ansible.
4. Run `send_test_email`, then try one real access request and one invitation.
   Check SPF/DKIM, and that the database container has no mail secret.

**Rollback:** set the switch to `false` and deploy. In-app notifications keep
working.

## Risks

| Risk | Answer |
|---|---|
| Too many emails | Defaults per kind, switches per category, recipient numbers checked on stage first. The provider's free tier allows 100 a day. |
| An email is sent twice | Possible if the worker dies between sending and saving. Accepted: rare and harmless. |
| Mail provider is slow | Only the worker and the inviting admin wait, at most the timeout. |
| Someone opens a notification after losing the right | The target page checks permissions again. |
| An open task is never resolved | Every way out of *pending* is in the wiring table and has a test. |

## Differences from #3520

- No `RecordingBackend`/`SmtpBackend`/`ConsoleBackend` classes (D5).
- A worker container instead of `send_notification_emails` on a host timer (D6).
- `access.invitation` is not a kind and creates no delivery row (D7).
- No `dedup_key`: every event fires once, on a guarded state change.
- Email switches per category are in scope; the issue excluded preferences.
- League admins also get roster requests in the app, not only the staff address.
- `access.request_expiring` is dropped.

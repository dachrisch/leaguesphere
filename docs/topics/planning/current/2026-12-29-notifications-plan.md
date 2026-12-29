# Implementation Plan — in-app notification center + pluggable email

Repo: `dachrisch/leaguesphere` (app code + `container/ansible` deploy unit)
Issue: #3520 — https://github.com/dachrisch/leaguesphere/issues/3520
Target: one PR (can be committed as a logical stack of phases; see "Delivery slices")

## Architecture in one picture

```
domain event (access / roster / dbaccess / team / gameday)
    │  notify(kind, recipients, params, url, actor, language)
    ▼
notifications.service
    ├── Notification (user FK, kind, params, url, read_at)        → in-app inbox
    └── EmailDelivery (recipient_email, kind, params, lang, state) → email channel
             │
             ├─ immediate best-effort send after commit
             └─ manage.py send_notification_emails (host timer) retries due rows
                         │
                         ▼
               NOTIFICATIONS_EMAIL_BACKEND
               ├── RecordingBackend (dev/stage/demo/test default)
               ├── SmtpBackend (prod: smtp.resend.com:587)
               └── Console/Locmem (dev/tests)
```

Key invariants:

- Notification rows belong to exactly one `User`; external addresses have only
  `EmailDelivery` rows.
- No mail is sent from inside a DB transaction; writes are atomic, sending is
  after commit or from the dispatcher command.
- The kind catalog is an explicit allow-list: adding a notification requires a
  catalog entry and a wiring call, so game/fan events cannot slip in.
- Sensitive token mails (invite link, future reset link) produce no persisted
  token: the delivery row carries kind/status only, the message is rendered and
  sent immediately after commit. Failure marks it failed so the admin can
  regenerate/resend.

## Task 1 — scaffold the `notifications` app

- New package `notifications/` with `apps.py`, `__init__.py`, `models.py`,
  `service.py`, `catalog.py`, `rendering.py`, `recipients.py`,
  `email/{__init__,base,recording,smtp,console}.py`, `views.py`, `urls.py`,
  `templatetags/notification_badge.py`, `templates/notifications/...`,
  `management/commands/send_notification_emails.py`,
  `management/commands/send_test_email.py`, `admin.py`, `migrations/0001_initial.py`,
  `AGENTS.md`, `tests/`.
- Add to `INSTALLED_APPS` in `league_manager/settings/base.py`.
- Include `path("notifications/", include("notifications.urls"))` in
  `league_manager/urls.py`.
- Add `.circleci/scope-mapping.txt` rules for the new app/templates/tests if the
  existing generic `**/*.py` rules do not cover them (run
  `python3 scripts/check_scope_coverage.py`); check `.importlinter` layers so
  `notifications` may import `core`, `access`? — **no**: domain apps import
  `notifications`, `notifications` imports only Django + `core` (no upward
  imports of `access`/`roster`/`gamedays`). Wiring lives in those apps.

## Task 2 — models and migration

`notifications/models.py`:

- `Notification`:
  - `user` FK `settings.AUTH_USER_MODEL`, `on_delete=CASCADE`, related name `notifications`
  - `category` CharField (choices or free with catalog validation)
  - `kind` CharField(64), `params` JSONField(default=dict)
  - `url` CharField(500, blank), `actor` FK User null/blank `SET_NULL`
  - `dedup_key` CharField(200, null=True, unique=True)  # nulls don't collide in MariaDB
  - `created_at`, `read_at` (null index)
  - Meta ordering `("-created_at", "-pk")`, indexes `(user, read_at)`,
    `(user, -created_at)`.
- `EmailDelivery`:
  - `notification` FK nullable `SET_NULL`, related name `deliveries`
  - `recipient_email` EmailField, `kind`, `params` JSONField, `language`
    CharField(10, default="de")
  - `sensitive` Bool (token-bearing; no retry), `dedup_key` nullable unique
  - `status` (`pending`, `sending`, `sent`, `failed`, `skipped`, `recorded`)
  - `attempts`, `next_attempt_at`, `sent_at`, `message_id`, `last_error`
    (truncated), `created_at`, `updated_at`
  - indexes `(status, next_attempt_at)`.
- Migration only creates new tables; no changes to existing tables, safe for
  blue-green app rollover and `RUN_MIGRATIONS=true`.

## Task 3 — kind catalog and rendering

- `catalog.py` declares every kind with:
  - `category`, allowed params (documented), `sensitive` flag,
    `channels={"in_app": True/False, "email": True/False}`, renderer function.
- `rendering.py` builds `(title, body, url)` for in-app and
  `(subject, text_body, html_body)` for email; all strings via
  `gettext`/`gettext_lazy`; new strings extracted into `locale/de` and `locale/en`
  (`notifications/locale` and project `locale` as the repo convention dictates).
- Rendering is deterministic from `kind + params`; params only contain IDs,
  names/numbers snapshot, dates, and non-secret text. Never tokens/passwords.
- Registry validation tests: every kind has renderers for supported languages
  and URL targets resolve where applicable.
- Email HTML template is a minimal branded wrapper (`templates/notifications/email/base.html`
  + text base) using existing brand assets and absolute `FRONTEND_URL` links,
  `Reply-To: info@leaguesphere.app`.

## Task 4 — recipients and service

`recipients.py` helpers:

- `user(user)` → in-app + email (if `user.email`).
- `email(address)` → external email only, validate address.
- Domain-specific helpers live in the respective apps, not in `notifications`
  (e.g. access uses `access.service.requests.approvers_for`; dbaccess queries
  users with `dbaccess.approve_requests`; team-leave uses league admin actors).

`service.py`:

- `notify(kind, recipients, params=None, url=None, actor=None, language=None, dedup_key=None)`:
  - validates kind against catalog; filters channels by catalog and recipient;
  - dedupes by `dedup_key` (skip silently if already present);
  - creates rows atomically;
  - for sensitive kinds: schedules an after-commit immediate send with a
    transient rendered message (no token in DB);
  - for normal kinds: schedules best-effort send for newly created pending
    deliveries via `transaction.on_commit`, catching and recording errors;
  - returns created objects for tests.
- `notify_quietly` not needed; callers must stay safe because failures are
  caught/logged inside the post-commit step.
- Never raises for mail failures; DB/config errors on row creation still follow
  normal transaction behaviour.

## Task 5 — email backends and settings

- `email/base.py`: `EmailMessage` dataclass (to, subject, text, html, reply_to,
  headers) + `EmailBackend.send(message) -> message_id`; raise
  `RetryableEmailError` / `FatalEmailError`.
- Backends:
  - `RecordingBackend`: logs at debug, returns synthetic id; delivery becomes
    `recorded`.
  - `SmtpBackend`: sends with Django `EmailMultiAlternatives` and
    `get_connection()` configured by `EMAIL_*` env; timeout from settings;
    maps SMTP/network errors to retryable and 5xx recipient errors to fatal.
  - `ConsoleBackend`, `LocmemBackend` for local/tests.
- Settings in `league_manager/settings/base.py` (defaults safe for tests/dev):
  - `NOTIFICATIONS_EMAIL_BACKEND = "...RecordingBackend"`
  - `NOTIFICATIONS_EMAIL_ENABLED = False`
  - `EMAIL_HOST`, `EMAIL_PORT=587`, `EMAIL_USE_TLS=True`, `EMAIL_HOST_USER`,
    `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL`, `EMAIL_TIMEOUT=10`,
    `FRONTEND_URL` (for absolute links in email; in-app uses relative URLs).
- `prod.py`: read env vars; if `NOTIFICATIONS_EMAIL_ENABLED` is truthy select
  `SmtpBackend`. Extend `_env_guard.py` (or a `notifications/checks.py` called
  from prod) to fail fast when enabled with missing host/user/password/from.
- `demo.py` keeps console/recording; `stage.py` stays recording unless later
  enabled explicitly. Tests force Locmem/Recording and assert no outbound
  socket.

## Task 6 — dispatcher, retries and admin

- `send_notification_emails [--limit N] [--max-attempts 5]`:
  - selects due `pending`/retryable rows (`next_attempt_at <= now`), claims
    atomically (`pending → sending`, using a transaction + `select_for_update`
    / conditional update; safe against concurrent web and timer runs);
  - renders and sends; on success `sent`; on retryable error sets `pending`
    with exponential backoff (1m, 5m, 30m, 2h) until max attempts then `failed`;
    on fatal error `failed`;
  - `sensitive` rows are not retried by the timer (token not stored);
  - `skipped` for no address/disabled channel;
  - prints a concise summary and logs failures without bodies/tokens.
- `send_test_email <address> [--kind ...]` (or direct management command) for
  the smoke test in staging/prod.
- Django admin: read-only list/filters for `Notification` and `EmailDelivery`
  (status, kind, attempts, last error, timestamps). No body/token display.
- Optional retention: `purge_notifications --days N` for read notifications and
  old deliveries (can follow later; note in docs).

## Task 7 — in-app notification center UI

- Views (`notifications/views.py`, all login-required, owner-scoped):
  - `NotificationListView` — `/notifications/`: list, `?unread=1`, pagination
    (25), unread count, "mark all read" POST form (CSRF).
  - `NotificationOpenView` — `/notifications/<pk>/open/`: only own row, mark
    `read_at`, validate stored URL is a relative path starting with `/` and not
    `//`, redirect; otherwise redirect to list.
  - `NotificationMarkAllReadView` — POST only.
- Template `notifications/list.html` extends site base; accessible headings,
  empty state, per-item icon/category label, relative times/timestamps,
  unread marker, action link; all CSS uses Bootstrap classes + `--ls-*` tokens
  (no hardcoded colours); add minimal styles to existing site stylesheet if
  needed (respect `do_not_edit` rules / build pipeline if present).
- Header integration in `league_manager/templates/includes/site_header.html`:
  - bell button (icon `bi-bell`) with unread badge linking to `/notifications/`
    on desktop + mobile, plus account-menu item "Benachrichtigungen/Notifications";
  - template tag `{% notification_badge as n %}` memoized on the request
    (mirror `access/templatetags/access_header.py`), one indexed count query for
    authenticated users; no query for anonymous/disabled;
  - keep the existing access requests badge separate.
- i18n: new strings in German source + English translation; templates `icon`
  via Bootstrap Icons already loaded.

## Task 8 — wire events

Add wiring at the existing service boundaries (keep the domain services free
of email specifics; they call `notify`):

1. **access**
   - `access/service/invitations.py::create()` and `regenerate()`: sensitive
     `access.invitation` email-only to `row.email`; absolute invite link built
     from `FRONTEND_URL` + `/access/invite/#<token>` (token only passed in the
     transient message, never persisted). Respect view flow: create/regenerate
     return `(row, token)`; sends after commit.
   - `access/service/requests.py::file()`: `access.request_created` to
     `approvers_for(target, requester_id)` users, excluding requester and
     users without email for the email part; link to approver inbox.
   - `access/service/requests.py::decide()`: `access.request_decided` to
     requester (link to own access page).
   - Optional Phase 2: reminder command kind `access.request_expiring` with
     `dedup_key` per request/recipient.
2. **roster**
   - Replace `roster.service.notification_service.RecordingBackend` usage with
     the new service. Preserve existing `NotificationRecord` model/table as
     legacy audit (do not backfill into the inbox; document in
     `roster/AGENTS.md` and keep `NotificationRecord` migration intact).
   - Map existing events: `transfer_initiated` / `transfer_decided` to league
     staff email (external, from `recipient_for()`), `player_change_requested`
     kinds to league staff email, `player_change_decided` to team account User
     (resolve `User.username == team.name`, in-app + email if present).
   - Keep existing German subject/body wording via catalog so behaviour is
     recognisable; update tests that currently assert `NotificationRecord`
     rows to assert new rows (and keep audit if desired).
3. **dbaccess**
   - `dbaccess/views.py` request creation (`state=requested`): notify users
     with `dbaccess.approve_requests` or superusers (exclude requester) with
     `dbaccess.request_created`; link to request detail.
   - Approval/rejection: notify requester `dbaccess.request_decided`.
4. **team leave/rename** (`gamedays/service/team_leave_rename_service.py`
   plus views where requests are created/decided):
   - notify league admins (`team.manage` at league scope) on pending request;
     notify requester on decision; link to `team-leave/<pk>/`.
5. **gameday team applications**
   - `gamedays/service/team_application_service.py::apply()`: notify gameday
     organisers/league admins (`gamedays.manage` or existing applicant-list
     permission) with `gameday.team_application_created`; link to organiser
     list (`gameday_applications` page).
6. **password reset (future)**: specify `account.password_reset` kind as
   sensitive email-only in docs/catalog only if the flow is added; do not
   build the flow here.

## Task 9 — deploy unit (`container/ansible`, compose, Vaultwarden wiring)

All inside the leaguesphere repo (this is the LeagueSphere deploy unit; the
infra repo only executes it):

- `.vwsecret.yml`: add `leaguesphere.main.email_resend_api_key` (do not add for
  stage/demo in this slice).
- `container/ansible/roles/ls_app/vars/secret_main.yaml`: add
  `email_resend_api_key: "{{ leaguesphere.main.email_resend_api_key }}"`
  (tracked ref only), plus mail config values (host `smtp.resend.com`, port
  `587`, from `LeagueSphere <noreply@leaguesphere.app>`, reply-to
  `info@leaguesphere.app`) as appropriate.
- New template `container/ansible/roles/ls_app/templates/ls.mail.env.j2`:
  ```
  FRONTEND_URL={{ app.frontend_url }}
  NOTIFICATIONS_EMAIL_ENABLED={{ 'true' if app.name == 'leaguesphere' else 'false' }}
  EMAIL_HOST=smtp.resend.com
  EMAIL_PORT=587
  EMAIL_USE_TLS=True
  EMAIL_HOST_USER=resend
  EMAIL_HOST_PASSWORD='{{ app.email_resend_api_key | default("") }}'
  DEFAULT_FROM_EMAIL='LeagueSphere <noreply@leaguesphere.app>'
  EMAIL_REPLY_TO='info@leaguesphere.app'
  EMAIL_TIMEOUT=10
  ```
  (final names match settings; stage retains `NOTIFICATIONS_EMAIL_ENABLED=false`.)
- `container/ansible/roles/ls_app/tasks/env.yaml`: render the new file to
  `<container_dir>/<app.container_dir>/ls.mail.env{{ env_suffix }}` with tag
  `ls.app.env.ls` (or add `ls.app.env.mail` if tag contract requires; keep
  existing `ls.app.env` umbrella working). **Do not** write the key into
  `ls.env`, which is also the `db` service's env_file.
- `deployed/docker-compose.yaml`: `app` service `env_file:` becomes a list
  `[ls.env, ls.mail.env]`; do not add the mail env to `db`, `www`, or
  `liveticker-stream`. (Check staging compose too if `ls.mail.env` is rendered
  for stage; empty/disabled values are safe.)
- Dispatcher timer: add tasks/templates under `ls_app` role for host-level
  systemd units (precedent: `ls_maintenance_probe` user timer,
  `ls_dbeaver_access` system timer; choose the role's existing systemd scope
  convention for prod host):
  - `ls-notifications-dispatch.service` oneshot:
    `docker exec leaguesphere.app python manage.py send_notification_emails --limit 50`
  - `.timer`: every minute (`OnCalendar=*:*:00` or equivalent), persistent=false.
  - Install only for the prod stack instance; systemd daemon-reload and
    enable/start. Document verify command (`systemctl list-timers ...`).
- Update `container/ansible/roles/ls_app/AGENTS.md` with the new env file,
  secret, timer and verify commands.
- Tests: add `container/ansible/tests/ls_app_env/test_mail_env.py` (render with
  fixture values via Jinja2; assert escaped quotes/structure and that
  `ls.env.j2` contains no mail secret), update compose tests/checks if any.

## Task 10 — docs, i18n, CI

- Add `notifications/AGENTS.md` (models, service API, catalog, backends,
  management commands, how to add a kind).
- Update `roster/AGENTS.md` notification paragraph (new service; old model
  legacy) and relevant feature docs (`docs/topics/features/...`).
- Update `docs/topics/deployment/infrastructure-policy.md`? No host changes
  outside Ansible; add a short "Notifications & email" section to
  `deployed/README.md` or repo docs if appropriate (the operator runbook lives
  in servyy-container `docs/leaguesphere-environments.md`).
- Regenerate translations (`python manage.py makemessages` / `compilemessages`
  per repo workflow) for de/en.
- Update `.circleci/scope-mapping.txt` if new paths are uncovered; run
  `python3 scripts/check_scope_coverage.py`.
- No committed plan file after merge; record the durable outcome in docs/AGENTS
  and, for infra steps, the servyy-container history entry.

## Verification

- Unit/integration: `pytest notifications access roster dbaccess gamedays` (or
  the repo's targeted suites) plus full `pytest` in CI; add tests for:
  - model constraints/dedup; catalog renderers de/en;
  - `notify()` channel/recipient matrix (user with/without email, external
    address, disabled email), transaction rollback leaves no rows;
  - sensitive kind: no token in persisted columns; failed immediate send ->
    status failed, no retry with body;
  - dispatcher claim concurrency/retry/backoff/max-attempts/fatal errors;
  - views ownership/404/redirect validation/CSRF/unread badge count; header
    query count (no N+1);
  - event wiring for access, roster, dbaccess, team leave/rename, team
    applications; existing roster notification tests adapted.
- Formatting/lint: `black .`, flake/pylint as repo requires, import-linter.
- Ansible template tests: run existing `container/ansible/tests` suite
  (`ls_app_env` etc.) with new tests; YAML lint.
- Local manual: run dev server with recording backend, trigger an access
  invitation/request, confirm badge + center + recorded delivery in admin.
- Stage: deploy container/stage via RC, confirm recording backend writes rows
  and still sends NO real emails.
- Prod smoke (after servyy-container infra): `docker exec leaguesphere.app
  python manage.py send_test_email <admin>`; trigger an invitation; verify
  Resend dashboard/logs, delivery row `sent`, email arrives with DKIM/SPF pass;
  check MariaDB container env does not contain the Resend key.

## Rollout and rollback

1. Merge app PR with `NOTIFICATIONS_EMAIL_ENABLED=false` effective for
   non-prod (prod env not yet rendered/key absent -> prod either recording
   backend until flag is turned on, or deploy mail env with
   `NOTIFICATIONS_EMAIL_ENABLED=false` first). **Order rule:** land code first
   with email disabled; ensure `_env_guard` requires credentials only when
   enabled.
2. Ensure Vaultwarden leaf + DNS records exist (servyy-container lane).
3. Run deploy-unit play from servyy-container:
   `cd ansible && ./servyy.sh --limit servy.lehel.xyz --tags ls.app`.
4. Enable `NOTIFICATIONS_EMAIL_ENABLED=true` for prod (via vars change /
   deploy-unit run), run `send_test_email`, then smoke a real flow.
5. Rollback: set `NOTIFICATIONS_EMAIL_ENABLED=false` and redeploy the env
   (recording continues, in-app unaffected). Schema is additive; reverting the
   app image leaves unused tables.

## Delivery slices (suggested commits, one PR)

1. `notifications` app core + UI + dispatcher + tests, recording backend,
   no domain wiring yet (dark launch).
2. Access permission events wiring + roster bridge; update existing tests.
3. dbaccess/team/gameday applications wiring.
4. `container/ansible` mail env + timer + compose changes + tests/docs.

## Risks

- **Secret scope**: `ls.env` is shared with the DB container; mitigated by the
  separate app-only `ls.mail.env`.
- **Blue-green swap + migrations**: new tables only; no writes to existing
  tables; migration runs on app start.
- **Token leakage**: never store token in notification/delivery rows; disable
  provider click/open tracking; never log rendered bodies of sensitive mails.
- **Free tier quota 100/day**: maintenance volume far below; dispatcher
  reference-limit and failed rows visible in admin; static template; still
  backoff caps retries so a stuck row cannot hammer the relay.
- **Header performance**: unread count is a single indexed query per
  authenticated request, memoized per request; check existing performance
  tests/query-count baselines.
- **Translation regressions**: catalog strings extracted for de/en; tests render
  both languages.

# [0035] Notifications: in-app inbox and email as a second channel

## Status

**Accepted 2026-12-29.** Implementation of #3520; the plan lives at
`docs/topics/planning/current/2026-12-29-notifications-plan.md` until the
implementation is complete.

## Context

Events that need a user or administrator to act were discovered by visiting the
right page. There was no general notification layer: `roster` recorded
`NotificationRecord` rows without sending mail, and access requests surfaced
only in the access inbox and its badge. Email had no shared path and no
delivery record.

## Decision

- **D1** One domain-facing call, `notifications.service.notify()`, and an
  explicit `notifications.catalog` allow-list of kinds. Domain services call it
  directly; no signals. An unknown kind or a missing/extra parameter is a
  programming error.
- **D2** In-app `Notification` rows and `EmailDelivery` rows are separate. A
  notification belongs to one `User`; a delivery needs only an address, so a
  league staff mailbox without an account receives mail too.
- **D3/D4** Each kind declares its default email channel in the catalog. In-app
  is always on. Users switch **email** per category in `EmailPreference`; an
  explicit choice wins over the kind default in both directions, and an account
  without an email address gets in-app only.
- **D5** Email uses Django's own `EMAIL_BACKEND` / `EMAIL_*` settings (SMTP to
  Resend in production, console in dev/demo, in-memory in tests). No custom
  backend classes.
- **D6** `notify()` writes rows in the caller's transaction and sends nothing.
  A worker container (`manage.py run_notification_worker`, modelled on
  `fan-push`) claims due deliveries under a row lock, sends, retries temporary
  errors with backoff up to 5 attempts, fails permanent 5xx replies at once and
  fails deliveries older than 3 days. With `NOTIFICATIONS_EMAIL_ENABLED` off
  (the default) pending rows become `recorded` and no network is touched.
- **D7** Invitation emails are not notification kinds. Their tokens never enter
  notification or delivery rows and are never logged.
- **D8** "Who should be told?" has one answer, `holders_of()` behind the
  `core.authz` port; domain apps never import `access`.
- **D9** A notification about an open task carries a `subject`
  (`<model>:<pk>`). `resolve(subject)` marks it read for every approver and
  skips its pending deliveries once the task is decided, withdrawn or expires.
- **D10** One unread number in the header, on the bell. Open access requests
  stay a line with a count in the account menu. The unread count travels on the
  authenticated user loaded for the request (a correlated subquery, so the
  header costs no extra query); direct callers use a 60-second per-user cache,
  like `access_header`.
- **D11** Email links to a user go through `/notifications/<pk>/open/`, so
  acting from the email also marks the item read. Only relative targets are
  followed.
- Retention: read notifications after 180 days, all notifications after 365
  days, finished deliveries after 90 days. Emails are German in the first
  version; in-app texts use the viewer's language.

## Consequences

The `notifications` app sits above `core` and below `gamedays` in
`.importlinter`; every domain app may import it and it imports only Django and
`core`. `roster.NotificationRecord` is no longer written; the table stays as
history. Adding a notification is one catalog entry with literal gettext keys
(ADR 0033), its `de`/`en` translations and one `notify()` call.

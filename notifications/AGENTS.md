# notifications/ — AGENTS.md

> Module guide. For repo-wide commands, testing setup, and deployment policy see the [root AGENTS.md](../AGENTS.md).

## Purpose
The in-app notification inbox (`/notifications/`), its header bell, per-category email switches, and the email delivery queue. Domain apps call `notify()` when something needs a user or administrator to act; `resolve(subject)` clears an open task's notifications once it is decided, withdrawn or expires. Decisions are recorded in [ADR 0035](../docs/topics/architecture/adr/0035-notifications-in-app-and-email.md).

## Key files
- `catalog.py` — the explicit allow-list of kinds (`Kind`), categories, declared parameters and default email channels. Adding a notification is an entry here, literal gettext keys, the `de`/`en` translations and one `notify()` call.
- `service.py` — `notify(kind, *, users=(), emails=(), params=None, url="", subject="", actor=None)`, `resolve(subject)`, `unread_count()` (60 s cache, like `access_header`) and `invalidate_unread_count()`.
- `models.py` — `Notification` (one user), `EmailDelivery` (one address, optional notification), `EmailPreference` (only explicit user choices).
- `rendering.py` — renders `kind + params` into title/body in the active language and builds the shared email message. Email links for a user go through `/notifications/<pk>/open/` (D11).
- `worker.py` + `management/commands/run_notification_worker.py` — claims due deliveries with `locked_at`, retries with backoff (max 5), takes over abandoned claims, fails permanent SMTP 5xx at once, fails rows older than 3 days, prunes old rows. With `NOTIFICATIONS_EMAIL_ENABLED` off, pending rows become `recorded`.
- `management/commands/notification_delivery_status.py` — one-query delivery report
  (`pending`, `due`, `stuck`, `failed`, `oldest_pending_age`, …); exits non-zero when
  `failed > 0`, so a cron/monitoring check can alert. `--allow-failures` only prints.
  `EmailDeliveryAdmin` lists `available_at`, `locked_at` and `last_error` next to the
  status filter (`/admin/notifications/emaildelivery/?status__exact=failed`).
- `management/commands/send_test_email.py` — smoke-test email through the configured backend.
- `views.py`, `urls.py`, `templates/notifications/` — list (25/page, unread filter, mark all read), open (own rows only, 404 otherwise, relative targets only), settings (one email switch per category).
- `templatetags/notification_bell.py` — the header bell's unread count. Authenticated requests carry it as `user.unread_notification_count` from `auth_backends.NotificationsBackend` (no extra query); other callers use the cached `unread_count()`. The bell markup lives in `league_manager/templates/includes/site_header.html`.
- `menu.py` — navigation/omnisearch entries.

## Conventions & gotchas
- **No mail in a web transaction.** `notify()` writes rows in the caller's transaction and sends nothing; the worker does the sending. Callers that need the write and a state change together use an explicit `transaction.atomic()` (`ATOMIC_REQUESTS` is off).
- **No secrets in params.** `params` holds IDs and display names only, never tokens, passwords or already translated text.
- **Translations are keys, written literally.** Keys are `notifications.<area>.<name>` per ADR 0033 and live in `notifications/locale/`. Run `python3 scripts/update_i18n_catalogs.py --app notifications`.
- **`EmailPreference` stores choices only.** Effective email is: the user's category choice if present, else the kind default, and only if `user.email` is set. Explicit `emails=` addresses always get a delivery (a staff mailbox has no `User`).
- **`resolve(subject)` before a decided notice.** `subject` is `<model>:<pk>`; decided/result notifications carry no subject so they stay unread.
- **A user's own action never notifies them** — `notify()` excludes `actor` from `users`.
- **The new kind must be in the catalog.** Unknown kinds raise `UnknownKind`; undeclared parameters raise `InvalidParams`.
- **Worker safety.** `last_error` and logs contain the error class/reason, never the message body or a token.

## Testing
`pytest notifications/tests --ds=test_settings` (or the normal pytest DB setup). Tests assert query counts. Worker tests use Django's locmem backend and `NOTIFICATIONS_EMAIL_ENABLED`; no test opens a network connection.

# SYSTEM_ADMIN "view as user" (impersonation) — design

Date: 2026-12-27. Issue: #3476 (sub-issue of #3470, F5 feature).
Branch: `fix/rbac-test-findings`.

## Intent and why

During the RBAC browser test a `SYSTEM_ADMIN` repeatedly had to log out and back
in as another account (`max2`, `spatz2`, `rbac-club`, `rbac-sk-spatz`, ...) to
see what that user actually sees: menus, effective permissions, masked or
unmasked data, available actions, `/access/my/`. `SYSTEM_ADMIN` already holds
every action, but scope differences, visibility masking, acting official,
active league and personal pages only show up when browsing *as* the user.

The owner asked for a "log in as a specific user" support tool and answered the
open design questions with **defaults** (2026-12-27):

1. **Read-only**: while viewing as a user, every write (unsafe HTTP method) is
   refused. Returning to the admin account re-enables writes.
2. **Surfaces**: all session-authenticated surfaces follow the session swap —
   server-rendered pages, `passcheck`, `scorecard_v2`, omnisearch, help chat.
   Knox-token frontends (`gameday_designer`, `journey_dashboard`, legacy
   `scorecard`) are out of scope for v1; the write block still applies to them.
3. **Who / whom**: only an active holder of the platform `SYSTEM_ADMIN` preset
   may start it. Targets: active accounts that are not `is_superuser` and not
   `SYSTEM_ADMIN` holders; never oneself.
4. **Entry and UX**: a picker `/access/impersonate/` with a user search, a
   link "Als Benutzer ansehen" in the account menu (for `SYSTEM_ADMIN`), and a
   button on the per-user grants page (#3475). A banner on every page says who
   is viewing as whom and offers "Zurück zu <admin>" (POST).
5. **Security**: simple POST with a browser confirm; no password re-entry, no
   expiry; only active `SYSTEM_ADMIN`; feature lives under `AUTHZ_CONTEXT`
   (when the flag is off nothing changes and no request pays a session query).
6. **Audit**: start/stop write an `ImpersonationAudit` row (admin, target,
   started_at, ended_at, IP, session key) plus an `authz.audit` log line; the
   rows are readable in the read-only Django admin.
7. **Session state**: start clean (the admin's `active_league` and official
   session keys are saved, cleared for the target) and restore them on stop.
   Logging out during a view-as session stops the view-as session and returns
   to the admin.

## Goals

- A `SYSTEM_ADMIN` can select an eligible account and browse the app as it.
- The banner is visible on every server-rendered page and in the `passcheck`
  and `scorecard_v2` shells; "Zurück zu <admin>" restores the admin in one click.
- Writes are refused by construction (middleware keyed on the session state,
  not on `request.user`, so a Knox token of the admin cannot write through).
- Start/stop are audited; the actor column always names the admin.
- No target session is touched; no password of the target is needed.

## Non-goals / anti-goals

- Acting/writing as the target (not in v1; the write guard is deliberate).
- Knox-token frontends (`gameday_designer`, `journey_dashboard`): they keep the
  admin's token and are out of scope; their writes are still blocked.
- Impersonation inside the Django admin, expiry/timeouts, password re-entry,
  targeting `SYSTEM_ADMIN`/superusers, or targeting inactive accounts.
- No new RBAC action or grant: the gate is the existing `SYSTEM_ADMIN` preset.
- No change to the kernel, the delegation rules or the official identity model.

## Approaches considered

1. **Session identity swap (chosen)** — `login(request, target)` swaps the
   session user; the session stores `{admin_id, admin_username, target_id,
   state, audit_id}`. Middleware refuses unsafe methods while the state exists
   (except the stop route and `/logout/`, which stops the view-as session).
   Pros: all session-auth pages/apps just work; small. Cons: writes would be
   attributed to the target, hence the write guard; token frontends still run
   as the admin but are blocked from writing.
2. **Read-only "view as" middleware with a separate effective actor** — real
   `request.user` stays the admin; templates and auth adapters must all read an
   effective user. Pros: no session swap. Cons: touches many `request.user`
   call sites and DRF session auth; far larger for the same outcome.
3. **One-time login link / target token** — works for token apps too, but token
   handling/leak risk and still writes as the target. Not chosen.

## Design

### Session state and lifecycle

`access/impersonation.py` owns the feature:

- `SESSION_KEY = "impersonation"` holds
  `{"admin_id", "admin_username", "target_id", "state": {"active_league",
  "official": {...}}, "audit_id"}`.
- `start_impersonation(request, admin_user, target)`: snapshots the admin's
  `active_league` and official session keys (`officials.identity` helpers),
  calls `login(request, target, backend=ModelBackend)`, creates the
  `ImpersonationAudit` row on the new session and stores the state (the admin's
  previous session is flushed by `login()`).
- `stop_impersonation(request)`: pops the state, logs the admin back in (flushes
  the target session), restores `active_league` + official keys, closes the
  audit row (`ended_at`). A missing/inactive admin ends in a logout.
- A feature gate `feature_enabled()` = `settings.AUTHZ_CONTEXT`: when off, the
  middleware and context processor do nothing (zero extra queries), and
  `may_impersonate` is false.

### Who may view as whom

- `may_impersonate(actor)`: feature on, `actor.is_user`, active account,
  `is_system_admin(actor)` (`grants_for` contains a `SYSTEM_ADMIN` preset).
- `can_be_impersonated(target, actor_user_id=...)`: target active, not
  `is_superuser`, not a `SYSTEM_ADMIN` holder, not oneself.
- `candidates(actor, query)`: active accounts matching username, e-mail or
  name (min. 2 chars, max 20) minus the actor, superusers and `SYSTEM_ADMIN`
  holders (one query).

### Middleware (read-only guard)

`access.impersonation.ImpersonationMiddleware` sits after
`AuthenticationMiddleware` and before `AuthzContextMiddleware`. It looks at the
session state (not `request.user`): on unsafe methods it returns a
self-contained 403 page (inline HTML, no template stack — it runs before the
message/authz middlewares) unless the path is `/access/impersonate/stop/` or
`/logout/`. Because it keys on the session, a Knox-token request from the same
browser (admin's token) is refused too. `/logout/` is wrapped by
`ImpersonationAwareLogoutView` (replacing `LogoutView` in the URLconf): it stops
the view-as session and returns to the admin instead of logging out.

### Views and UI

- `GET /access/impersonate/` (`access-impersonate`): `SYSTEM_ADMIN` picker
  (anonymous → login; others → 403; while impersonating → redirect home).
  `?q=` searches eligible accounts; a POST form per row starts the view-as.
- `POST /access/impersonate/start/` (`access-impersonate-start`): validates the
  target; starts; redirects to a safe `next` else `home`; error message for an
  invalid target.
- `POST /access/impersonate/stop/` (`access-impersonate-stop`): stops; safe
  `next` else `home`.
- Account menu (`site_header.html`): "Als Benutzer ansehen" link when the
  access header's `impersonate_url` is set (computed in the existing
  `access_header` tag from the already-cached actor grants — no extra query).
- `access/templates/access/user_roles.html` (#3475 user page): "Als Benutzer
  ansehen" button when the target is eligible.
- `includes/impersonation_banner.html` + context processor
  `access.context_processors.impersonation` (session only, no query; returns
  `None` when the flag is off): a yellow bar with "Angemeldet als <target>
  (Ansicht durch <admin>). Änderungen sind gesperrt." and a POST form "Zurück
  zu <admin>". Included in `base.html`, `passcheck/index.html` and
  `scorecard_v2/index.html`.

### Audit

`access.models.ImpersonationAudit`: `admin`, `admin_label`, `target`,
`target_label`, `started_at`, `ended_at`, `ip`, `session_key`; append-only
(`save()` refuses updates; `ended_at` is set with a queryset `update`). Read-only
registered in `access/admin.py` (`ImpersonationAuditAdmin(ReadOnlyAdmin)`).
Exported-model coverage: listed in `access.service.export_league.NOT_EXPORTED`
and `scripts/tenancy_matrix.txt` (platform audit trail, no league).

## Files

- `access/impersonation.py` — session swap, eligibility, middleware, audit.
- `access/views/impersonation.py` — picker/start/stop + logout view.
- `access/models/audit.py`, `access/migrations/0011_impersonationaudit.py`,
  `access/models/__init__.py`, `access/admin.py`.
- `access/context_processors.py`, `access/templatetags/access_header.py`,
  `access/views/roles.py` (button context), `access/urls.py`.
- `officials/identity.py` — `snapshot_session`/`clear_session`/`restore_session`.
- `league_manager/settings/base.py` (middleware + context processor),
  `league_manager/urls.py` (logout view), `league_manager/templates/base.html`,
  `league_manager/templates/includes/site_header.html`,
  `league_manager/templates/includes/impersonation_banner.html`.
- `passcheck/templates/passcheck/index.html`,
  `scorecard_v2/templates/scorecard_v2/index.html`.
- `access/templates/access/impersonate.html`, `access/templates/access/user_roles.html`.
- Tests: `access/tests/test_impersonation.py`.

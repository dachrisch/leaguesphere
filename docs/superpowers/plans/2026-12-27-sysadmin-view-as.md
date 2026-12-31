# SYSTEM_ADMIN "view as user" (impersonation) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A `SYSTEM_ADMIN` can select an eligible account, view the app read-only as that user (banner + one-click back), with start/stop audited and the admin's session state restored.

**Architecture:** Session identity swap in `access/impersonation.py` (plus a middleware write guard keyed on the session state), three small views under `/access/impersonate/`, a read-only `ImpersonationAudit` model, an `access_header` menu link, a session-only banner context processor included in `base.html`, `passcheck` and `scorecard_v2`, and a logout view wrapper. Gated on `AUTHZ_CONTEXT` and the `SYSTEM_ADMIN` preset.

**Tech Stack:** Django 6.1, sessions, templates, MariaDB; pytest with `--nomigrations`.

**Spec:** `docs/superpowers/specs/2026-12-27-sysadmin-view-as-design.md`

## Global Constraints

- Branch `fix/rbac-test-findings`; commits signed (`git commit -s`), conventional commits.
- Local pytest pins `AUTHZ_CONTEXT=false`, `AUTHZ_OFFICIAL_LINK=false`; the feature's tests use `@override_settings(AUTHZ_CONTEXT=True)`.
- Feature inert when `AUTHZ_CONTEXT` is off (middleware/context processor add zero queries).
- Read-only: unsafe methods refused during impersonation except stop + logout (logout stops).
- Only active `SYSTEM_ADMIN`; targets active, non-`SYSTEM_ADMIN`, non-superuser, never self.
- New tests need query assertions or a `# query-assertion-exempt: <reason>` pragma; 100% branch coverage of new/changed Python functions; `black`.
- New model needs `scripts/tenancy_matrix.txt` row and `export_league.NOT_EXPORTED` entry.

## Review Focus

- A Knox token of the admin is sent from the same browser during impersonation — the middleware keys on the session state (not `request.user`) so the write is refused, not executed as admin. (Task 4, `test_writes_are_blocked_including_token_requests`)
- Logging out while viewing as someone — ends the view-as session and returns to the admin instead of logging the admin out. (Task 5, `test_logout_during_impersonation_returns_to_the_admin`)
- The admin's `active_league` and Moodle official session keys must not leak to the target and must come back on stop. (Task 3, `test_start_clears_target_state_and_stop_restores_admin_state`)
- The admin was deactivated while viewing as someone — stop must log out cleanly and close the audit row, not 500. (Task 3, `test_stop_with_a_missing_admin_logs_out`)
- Starting twice, or on an ineligible account (self, superuser, another system admin, inactive) — refused with no audit row and no session change. (Task 3 + Task 4, `test_invalid_targets_and_callers_are_refused`, `test_starting_while_impersonating_is_refused`)

---

### Task 1: Audit model, migration, admin, export/tenancy coverage

**Files:** `access/models/audit.py`, `access/models/__init__.py`, `access/admin.py`, `access/migrations/0011_impersonationaudit.py`, `access/service/export_league.py`, `scripts/tenancy_matrix.txt`, `access/tests/test_impersonation.py`

**Interfaces:**
- Produces: `ImpersonationAudit` (admin, admin_label, target, target_label, started_at, ended_at, ip, session_key; append-only on `save()`; `ended_at` closed via queryset `update`); read-only `ImpersonationAuditAdmin`.

- [x] Model with append-only `save()` guard; export in `access.models`; read-only admin registration.
- [x] `makemigrations access` → `0011_impersonationaudit`; migrate local DB.
- [x] `NOT_EXPORTED` entry in `export_league.py`; matrix row `access.ImpersonationAudit | global | non-public`; `PERSONAL_FIELDS` labels.
- [x] Tests: registry, permissions false, append-only, tenancy/export coverage pass.

### Task 2: Official session helpers + impersonation core (session swap + eligibility)

**Files:** `officials/identity.py`, `access/impersonation.py`, `access/tests/test_impersonation.py`

**Interfaces:**
- `officials.identity.snapshot_session(session) -> dict`, `clear_session(session)`, `restore_session(session, saved)`
- `access.impersonation`: `is_system_admin(actor) -> bool`, `may_impersonate(actor) -> bool`, `can_be_impersonated(target, *, actor_user_id=None) -> bool`, `candidates(actor, query, limit=20) -> list`, `state_of(request) -> dict | None`, `is_impersonating(request) -> bool`, `start_impersonation(request, admin_user, target) -> ImpersonationAudit`, `stop_impersonation(request) -> bool`, `feature_enabled() -> bool`.
- Session key `access.impersonation.SESSION_KEY = "impersonation"`.

- [x] Helpers in `officials/identity.py` (snapshot/clear/restore; tested directly).
- [x] `start_impersonation`: snapshot admin session prefs, `login()` target (flushes admin session), create audit row, store state; `stop_impersonation`: pop state, `login()` admin, restore prefs, close audit; missing/inactive admin → `logout()` + close audit.
- [x] Tests for swap, restore, invalid targets, missing admin, corrupt session value.

### Task 3: Middleware + logout view + URLs

**Files:** `access/impersonation.py` (`ImpersonationMiddleware`), `access/views/impersonation.py` (`ImpersonationAwareLogoutView`), `league_manager/settings/base.py`, `league_manager/urls.py`, `access/urls.py`, `access/tests/test_impersonation.py`

**Interfaces:**
- Middleware `access.impersonation.ImpersonationMiddleware` after `AuthenticationMiddleware`, before `AuthzContextMiddleware`; creates a self-contained 403 page (inline HTML, `get_token`) for unsafe methods except `access-impersonate-stop` and `logout`.
- `ImpersonationAwareLogoutView(LogoutView)` stops the view-as session on POST when impersonating.
- URLs: `access-impersonate`, `access-impersonate-start`, `access-impersonate-stop`.

- [x] Middleware with `AUTHZ_CONTEXT` gate; inline blocked page; token-write test.
- [x] Replace `LogoutView` in `league_manager/urls.py` with `ImpersonationAwareLogoutView`.
- [x] Tests: blocked POST (incl. Knox token), reads allowed, logout returns to admin, stop route 405/303, anonymous login redirect.

### Task 4: Views + templates + header link + banner + user-page button

**Files:** `access/views/impersonation.py`, `access/views/roles.py`, `access/urls.py`, `access/templates/access/impersonate.html`, `access/templates/access/user_roles.html`, `access/context_processors.py`, `access/templatetags/access_header.py`, `league_manager/templates/includes/impersonation_banner.html`, `league_manager/templates/includes/site_header.html`, `league_manager/templates/base.html`, `passcheck/templates/passcheck/index.html`, `scorecard_v2/templates/scorecard_v2/index.html`, `league_manager/settings/base.py`, `access/tests/test_impersonation.py`

**Interfaces:**
- `ImpersonationPickerView` (`GET /access/impersonate/`, template `access/impersonate.html`), `ImpersonationStartView` (`POST .../start/`, safe `next`), `ImpersonationStopView` (`POST .../stop/`).
- Context processor `access.context_processors.impersonation` → `{"impersonation": None | {"admin_username", "admin_id"}}` (session only, `None` when flag off).
- `access_header` result gains `impersonate_url` for `SYSTEM_ADMIN` (cached actor grants, no extra query); `is_system_admin` tolerates mocked non-`Actor` sentinels.
- `UserRolesView` context gains `can_impersonate` (button on `user_roles.html` for eligible targets).

- [x] Picker with min 2 chars / 20 results; start/stop with safe next; messages.
- [x] Banner include in base/passcheck/scorecard_v2; menu link; user page button.
- [x] Tests: gate, candidates filter, menu link only for system admin, start redirects, banner in all shells, button eligibility, flag-off robustness (`test_request_context`, `test_site_header` green).

### Task 5: Verification

- [x] `access/tests/test_impersonation.py` (17 tests), `access/tests/test_roles_sysadmin.py`, `access/tests/test_request_context.py`, `access/tests/test_export_league.py`, `league_manager/tests/test_site_header.py`, `passcheck/tests`, `scorecard_v2/tests`.
- [x] Live check on the local prod-dump DB as `admin` → `max2`: picker lists `max2`, start lands on target session with banner, POST `/access/switch-league/` → 403 blocked page, stop returns to `admin`, audit row closed (probe row removed afterwards).
- [x] `black`, query-assertion, source-size, branch-coverage checks.

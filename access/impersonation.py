"""SYSTEM_ADMIN "view as user" (impersonation) — F5 feature, issue #3476.

Defaults chosen by the owner (2026-12-27):

- **Read-only**: while impersonating, every unsafe HTTP method is refused
  (403) except the stop route and ``/logout/``, which stops impersonation and
  returns to the admin (``ImpersonationAwareLogoutView``). The check lives in
  ``ImpersonationMiddleware`` and looks at the *session*, so a Knox-token
  request carrying the impersonation session cookie is refused too (the token
  auth would otherwise act as the admin).
- **Who may impersonate**: an active ``SYSTEM_ADMIN`` grant holder only
  (``may_impersonate``). Targets: active accounts that are neither
  ``is_superuser`` nor ``SYSTEM_ADMIN`` holders, never oneself.
- **How**: the Django session identity is swapped with ``login()`` (so every
  session-authenticated surface — server pages, passcheck, scorecard_v2,
  omnisearch, help chat — sees the target). Knox-token frontends
  (gameday_designer, journey_dashboard) keep the admin's token and are out of
  scope for v1; the middleware's write block still applies to them.
- **Clean slate and restore**: the admin's ``active_league`` key and the
  official session keys (``officials.identity``) are saved in the session state
  and cleared for the target; ``stop_impersonation`` logs the admin back in,
  puts the saved keys back and ends the ``ImpersonationAudit`` row.
- **Audit**: every start/stop writes an ``ImpersonationAudit`` row (plus the
  ``authz.audit`` logger); rows are readable in the read-only Django admin.
- No password of the target is needed; no expiry (ends on stop/logout).
"""

import logging
from typing import List, Optional

from django.conf import settings
from django.contrib.auth import get_user_model, login, logout
from django.db.models import Q
from django.http import HttpResponseForbidden
from django.middleware.csrf import get_token
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape
from django.utils.translation import gettext as _

from access.models import Grant, ImpersonationAudit
from access.policy import grants_for
from core.authz import Actor
from core.authz.sources import SESSION_KEY as ACTIVE_LEAGUE_KEY
from officials import identity as official_identity

logger = logging.getLogger("authz.audit")

SESSION_KEY = "impersonation"
BACKEND = "django.contrib.auth.backends.ModelBackend"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})
MIN_QUERY = 2


def is_system_admin(actor: Actor) -> bool:
    """Does the actor hold the platform ``SYSTEM_ADMIN`` preset?

    A non-``Actor`` (tests that mock the header's ``actor_for`` with a bare
    sentinel) holds nothing.
    """
    if not hasattr(actor, "cache"):
        return False
    return any(held.preset == "SYSTEM_ADMIN" for held in grants_for(actor))


def feature_enabled() -> bool:
    """The view-as feature belongs to the RBAC context flag (R1: nothing
    changes while it is off, and no request pays a session query then)."""
    return bool(getattr(settings, "AUTHZ_CONTEXT", False))


def may_impersonate(actor: Actor) -> bool:
    """F5 (#3476): an active ``SYSTEM_ADMIN`` account may view as a user."""
    if not feature_enabled() or not actor.is_user:
        return False
    user = actor.user
    return bool(getattr(user, "is_active", False)) and is_system_admin(actor)


def can_be_impersonated(target, *, actor_user_id: Optional[int] = None) -> bool:
    """Whether ``target`` may be viewed as (active, not superuser, not another
    ``SYSTEM_ADMIN``, never oneself). One query for the SYSTEM_ADMIN check."""
    if target is None or not getattr(target, "is_active", False):
        return False
    if getattr(target, "is_superuser", False):
        return False
    if actor_user_id is not None and target.pk == actor_user_id:
        return False
    return not Grant.objects.filter(user_id=target.pk, preset="SYSTEM_ADMIN").exists()


def candidates(actor: Actor, query: str, limit: int = 20) -> List:
    """Active accounts matching ``query`` (username, e-mail or name), excluding
    the actor, superusers and ``SYSTEM_ADMIN`` holders. One query; empty for a
    query shorter than two characters."""
    needle = (query or "").strip()
    if len(needle) < MIN_QUERY:
        return []
    admins = Grant.objects.filter(preset="SYSTEM_ADMIN").values("user_id")
    return list(
        get_user_model()
        .objects.filter(is_active=True)
        .filter(
            Q(username__icontains=needle)
            | Q(email__icontains=needle)
            | Q(first_name__icontains=needle)
            | Q(last_name__icontains=needle)
        )
        .exclude(pk=actor.user_id)
        .exclude(is_superuser=True)
        .exclude(pk__in=admins)
        .order_by("username")[:limit]
    )


def state_of(request) -> Optional[dict]:
    """The stored impersonation state of this session, or ``None``."""
    session = getattr(request, "session", None)
    if session is None:
        return None
    state = session.get(SESSION_KEY)
    return state if isinstance(state, dict) else None


def is_impersonating(request) -> bool:
    return state_of(request) is not None


def _snapshot_admin_session(session) -> dict:
    league = session.get(ACTIVE_LEAGUE_KEY)
    return {
        "active_league": (
            league if isinstance(league, int) and not isinstance(league, bool) else None
        ),
        "official": official_identity.snapshot_session(session),
    }


def _save_state(session, admin, target, saved: dict, audit) -> None:
    session[SESSION_KEY] = {
        "admin_id": admin.pk,
        "admin_username": admin.get_username(),
        "target_id": target.pk,
        "state": saved,
        "audit_id": audit.pk,
    }


def _close_audit(audit_id) -> None:
    if audit_id is None:
        return
    ImpersonationAudit.objects.filter(pk=audit_id, ended_at__isnull=True).update(
        ended_at=timezone.now()
    )


def start_impersonation(request, admin_user, target) -> ImpersonationAudit:
    """Swap the session to ``target``; the admin's preferences are saved in the
    state and restored by ``stop_impersonation``."""
    saved = _snapshot_admin_session(request.session)
    login(request, target, backend=BACKEND)
    # login() flushed the admin's session: record the state on the new one
    audit = ImpersonationAudit.objects.create(
        admin=admin_user,
        admin_label=f"user:{admin_user.pk}",
        target=target,
        target_label=f"user:{target.pk}",
        ip=(request.META.get("REMOTE_ADDR") or "")[:45],
        session_key=request.session.session_key or "",
    )
    _save_state(request.session, admin_user, target, saved, audit)
    logger.info(
        "impersonation start admin=%s target=%s audit=%s",
        admin_user.pk,
        target.pk,
        audit.pk,
    )
    return audit


def stop_impersonation(request) -> bool:
    """End the view-as session: restore the admin's identity and preferences.
    Returns ``False`` when the session was not impersonating."""
    state = state_of(request)
    if state is None:
        return False
    saved = state.get("state") or {}
    audit_id = state.get("audit_id")
    admin_id = state.get("admin_id")
    target_id = state.get("target_id")
    session = request.session
    # drop the impersonation keys before login() (which may keep or flush)
    session.pop(SESSION_KEY, None)
    admin = get_user_model().objects.filter(pk=admin_id).first()
    if admin is None or not admin.is_active:
        logout(request)
        _close_audit(audit_id)
        logger.info(
            "impersonation stop admin=%s target=%s audit=%s (admin missing/inactive)",
            admin_id,
            target_id,
            audit_id,
        )
        return True
    login(request, admin, backend=BACKEND)
    if saved.get("active_league") is not None:
        request.session[ACTIVE_LEAGUE_KEY] = saved["active_league"]
    official_identity.restore_session(request.session, saved.get("official") or {})
    _close_audit(audit_id)
    logger.info(
        "impersonation stop admin=%s target=%s audit=%s", admin_id, target_id, audit_id
    )
    return True


class ImpersonationMiddleware:
    """F5 (#3476): refuse writes while the session is a view-as session.

    Runs after ``AuthenticationMiddleware`` and before the authz middleware.
    It reads the session state (not ``request.user`` and not DRF's token auth),
    so an API call with the admin's Knox token during an impersonation session
    is refused too. ``GET/HEAD/OPTIONS/TRACE`` pass; the stop route and the
    logout route pass so the view can end the impersonation. Exempt URLs are
    resolved from the URLconf, unknown paths are refused by default.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not feature_enabled():
            return self.get_response(request)
        state = state_of(request)
        if state is not None:
            request.impersonation = state
            if request.method not in SAFE_METHODS:
                allowed = self._allowed_paths()
                if request.path not in allowed:
                    return self._blocked(request, state)
        return self.get_response(request)

    @staticmethod
    def _allowed_paths():
        return {
            reverse("access-impersonate-stop"),
            reverse("logout"),
        }

    @staticmethod
    def _blocked(request, state):
        """A self-contained 403 page: it is rendered before the authz and
        message middlewares run, so it must not depend on the template stack."""
        username = escape(
            request.user.get_username() if request.user.is_authenticated else ""
        )
        admin = escape(str(state.get("admin_username") or ""))
        stop = reverse("access-impersonate-stop")
        token = get_token(request)
        from django.utils.translation import get_language

        lang = escape((get_language() or "de")[:2])
        title = escape(_("Ansicht als Benutzer gesperrt"))
        heading = escape(_("Änderungen sind in der Ansicht als Benutzer gesperrt"))
        lead = escape(_("Sie sehen die App gerade als"))
        rules = escape(
            _(
                "an. In dieser Ansicht sind nur lesende Seiten erlaubt. Kehren Sie "
                "zuerst zu Ihrem eigenen Konto zurück, um etwas zu ändern."
            )
        )
        back = escape(_("Zurück zu"))
        body = (
            f"<!doctype html><html lang='{lang}'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width, initial-scale=1'>"
            f"<title>{title}</title></head>"
            "<body style='font-family: system-ui, sans-serif; max-width: 34rem; margin: 3rem auto; padding: 0 1rem;'>"
            f"<h1 style='font-size: 1.25rem;'>{heading}</h1>"
            f"<p>{lead} <strong>{username}</strong> {rules}</p>"
            f"<form method='post' action='{stop}'>"
            f"<input type='hidden' name='csrfmiddlewaretoken' value='{token}'>"
            f"<button type='submit'>{back} {admin}</button></form>"
            "</body></html>"
        )
        return HttpResponseForbidden(body)

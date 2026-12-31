"""Who is signed in as an official.

Officials log in through Moodle, not Django: the only link between a visitor
and an ``Official`` row is one session key. This module is the single owner
of that key, so other apps (``home``) and the RBAC identity link
(``Official.user``, R2-2) have one place to read and change it instead of
importing a constant from a view module (architecture scan 2026-11-28, B12).

With ``settings.AUTHZ_OFFICIAL_LINK`` on (off by default, removed in R7-2), a
Django user whose account is linked to an official (``Official.user``) acts as
that official without a Moodle session. The Moodle session wins when both exist,
and signing out as the official also ends the fallback until the next sign-in.
"""

from django.conf import settings

from officials.constants import MOODLE_LOGGED_IN_USER

_LINKED = "_linked_official_id"
# Set by ``sign_out_official``: the linked account stops acting as its official.
_SIGNED_OUT = "officials_signed_out"


def acting_official_id(request) -> int | None:
    """The Official the Moodle session is logged in as, if any; with the link
    flag on, else the official linked to the signed-in Django user."""
    official_id = moodle_official_id(request)
    if (
        official_id is None
        and settings.AUTHZ_OFFICIAL_LINK
        and not request.session.get(_SIGNED_OUT)
    ):
        official_id = _linked_official_id(request)
    return official_id


def moodle_official_id(request) -> int | None:
    """The Official the Moodle session is logged in as, never the account link."""
    return request.session.get(MOODLE_LOGGED_IN_USER)


def _linked_official_id(request) -> int | None:
    """``Official.user``'s official for the request's user: one query, cached on
    the request (``acting_official_id`` is asked several times per request)."""
    if not hasattr(request, _LINKED):
        official_id = None
        user = getattr(request, "user", None)
        if getattr(user, "is_authenticated", False):
            from officials.models import Official

            official_id = (
                Official.objects.filter(user_id=user.pk)
                .values_list("pk", flat=True)
                .first()
            )
        setattr(request, _LINKED, official_id)
    return getattr(request, _LINKED)


def sign_in_official(request, official_id: int, rotate_session: bool = True) -> None:
    """Record ``official_id`` as signed in.

    ``rotate_session`` cycles the session key first: signing in crosses a
    privilege boundary, so a fixated anonymous session must not carry over.
    """
    if rotate_session:
        request.session.cycle_key()
    request.session[MOODLE_LOGGED_IN_USER] = official_id
    request.session.pop(_SIGNED_OUT, None)


def sign_out_official(request) -> None:
    request.session.pop(MOODLE_LOGGED_IN_USER, None)
    if settings.AUTHZ_OFFICIAL_LINK:
        request.session[_SIGNED_OUT] = True


def snapshot_session(session) -> dict:
    """The official session keys as a plain dict (for ``view as`` restore)."""
    return {
        key: session[key]
        for key in (MOODLE_LOGGED_IN_USER, _SIGNED_OUT)
        if key in session
    }


def clear_session(session) -> None:
    """Drop the official session keys (a clean slate for a viewed account)."""
    session.pop(MOODLE_LOGGED_IN_USER, None)
    session.pop(_SIGNED_OUT, None)


def restore_session(session, saved: dict) -> None:
    """Put a ``snapshot_session`` dict back, replacing current official keys."""
    clear_session(session)
    for key, value in (saved or {}).items():
        if key in (MOODLE_LOGGED_IN_USER, _SIGNED_OUT):
            session[key] = value

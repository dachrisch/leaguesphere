"""Navigation helpers and URL names for the officials self-service views.

``safe_next`` is the open-redirect guard every write view uses, and the
``*_url`` helpers build the return targets. The URL names live here so the
views, the policy gate and ``officials/urls.py`` cannot drift apart.
"""

import re
from datetime import datetime
from urllib.parse import urlencode, urlsplit

from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _

from officials.identity import acting_official_id
from officials.models import Official

CLAIM_URL_NAME = "view-officials-selfservice-claim"
ASSIGNMENTS_URL_NAME = "view-officials-game-officials-appearance"
ADD_ASSIGNMENT_URL_NAME = "view-officials-selfservice-add-assignment"
UNASSIGN_URL_NAME = "view-officials-selfservice-unassign"
EXTERNAL_EDIT_URL_NAME = "view-officials-selfservice-external-edit"
EXTERNAL_DELETE_URL_NAME = "view-officials-selfservice-external-delete"
DFFL_DELETE_URL_NAME = "view-officials-selfservice-dffl-delete"
MULTI_ADD_URL_NAME = "view-officials-selfservice-external-multi-add"


def safe_next(request, default: str | None = None) -> str:
    """The ``next`` target if it is a page inside ``/officials/`` or
    ``/matchreport/``, else the sign-up list.

    Anything absolute (``https://…``, protocol-relative ``//host``) or outside
    the app (``/admin/``) is discarded, so the login page cannot be used as an
    open redirect. Matchreport gameday pages are allowed because the
    "Zuordnen"/"Zuordnung aufheben" links there pass their detail URL along.
    """
    fallback = default or reverse("view-officials-sign-up-list")
    target = (request.POST.get("next") or request.GET.get("next") or "").strip()
    if not (
        target.startswith("/officials/") or target.startswith("/matchreport/")
    ) or target.startswith("//"):
        return fallback
    parsed = urlsplit(target)
    if (
        parsed.scheme or parsed.netloc
    ):  # pragma: no branch -- unreachable after the startswith guard; defence in depth
        return fallback
    # The sign-up add/cancel views act on GET. A crafted login link must not
    # be able to ride the remembered ``next`` into one of those writes.
    if re.match(r"^/officials/gameday/sign-up/\d+/(add|cancel)/$", parsed.path):
        return fallback
    # Django's own guard covers the absolute/backslash variants as well;
    # CodeQL recognises it as the sanitizer for a redirect target derived
    # from ``next`` (the py/url-redirection alerts on these views). Always
    # True for the relative paths that reach here.
    if not url_has_allowed_host_and_scheme(
        target, allowed_hosts=None
    ):  # pragma: no branch -- always True for the relative paths that reach here; CodeQL sanitizer
        return fallback
    return target


def login_url_for(request) -> str:
    """The Moodle login URL, remembering the page the visitor came from."""
    query = urlencode({"next": request.get_full_path()})
    return f"{reverse('view-officials-moodle-login')}?{query}"


def selfservice_banner_context(request, official: Official | None = None) -> dict:
    """Banner data for the two list pages (login button / logged-in state).

    ``official`` is the *profile owner* on the gamelist page. It may only be
    used as a fallback for resolving a name when the session points at an
    official whose row no longer exists: with a session the banner must name
    the acting official, not the person whose profile happens to be open.
    Anonymous visitors get no name at all, so they keep seeing the login
    button instead of being told they are "angemeldet als" somebody else.
    """
    from .policy import is_officials_staff  # policy imports this module

    moodle_official_id = acting_official_id(request)
    acting_name = None
    officials_staff = is_officials_staff(request)
    if officials_staff and request.user.is_authenticated:
        acting_name = request.user.username
    elif moodle_official_id is not None:
        session_official = Official.objects.filter(pk=moodle_official_id).first()
        display_official = session_official or official
        if display_official is not None:
            acting_name = f"{display_official.first_name} {display_official.last_name}"
    return {
        "moodle_official_id": moodle_official_id,
        "is_staff": officials_staff,
        "acting_name": acting_name,
        "login_url": login_url_for(request),
        "logout_url": reverse("view-officials-sign-out"),
    }


def assignments_return_url(request) -> str:
    """Where a write started: the ``next`` passed along, else the list."""
    return safe_next(request, default=reverse(ASSIGNMENTS_URL_NAME))


def profile_gamelist_url(official: Official, season: int) -> str:
    return reverse(
        "view-officials-profile-gamelist",
        kwargs={"pk": official.pk, "season": season},
    )


def dffl_return_url(request, official: Official | None, season: int) -> str:
    """Where a DFFL unassign returns: the validated ``next``, else the profile.

    The profile gamelist is the historical destination, so flows without a
    ``next`` (e.g. the profile page's own "Zuordnung aufheben" button) keep
    behaving exactly as before.
    """
    fallback = (
        profile_gamelist_url(official, season)
        if official is not None
        else reverse(ASSIGNMENTS_URL_NAME)
    )
    return safe_next(request, default=fallback)


def season_from_request(request) -> int:
    """Season of the Einsätze list the visitor came from, defaulting to today.

    The list link carries ``?season=<year>``; the add-assignment page passes it
    on through the gameday step and the final POST so both steps stay in the
    same season. An absent or malformed value falls back to the current year.
    """
    raw = request.GET.get("season") or request.POST.get("season")
    if raw:
        try:
            return int(raw)
        except (TypeError, ValueError):
            pass
    return datetime.today().year


def _form_error_message(form) -> str:
    """First field error with its label, so the message names the field."""
    for field_name, messages in form.errors.items():
        label = (
            form.fields[field_name].label if field_name in form.fields else field_name
        )
        return f"{label}: {messages[0]}".strip()
    return _("officials.selfservice.check_input")

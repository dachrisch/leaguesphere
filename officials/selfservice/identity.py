"""Moodle identity for the officials self-service module.

Remember-me cookie handling, the session restore and the two name-matching
helpers. Nothing in here decides whether a write is allowed - that is
``policy.py`` - so the name helpers can also be used by the list views for
display and highlighting.
"""

import re
from http.cookies import SimpleCookie

from django.conf import settings

from officials.constants import (
    LEGACY_REMEMBER_COOKIE_PATH,
    MOODLE_REMEMBER_COOKIE,
    REMEMBER_COOKIE_PATH,
)
from officials.identity import acting_official_id, sign_in_official
from officials.models import Official
from officials.service.remember_me import (
    REMEMBER_ME_MAX_AGE,
    RememberMeService,
    RestoreResult,
)


def set_remember_cookie(response, value) -> None:
    """Issue/rotate the remember-me cookie. Lives here so both the list views
    (via ``views.py``) and this module's gate can set it."""
    response.set_cookie(
        MOODLE_REMEMBER_COOKIE,
        value,
        max_age=int(REMEMBER_ME_MAX_AGE.total_seconds()),
        httponly=True,
        secure=not settings.DEBUG,
        samesite="Lax",
        path=REMEMBER_COOKIE_PATH,
    )


def delete_remember_cookie(response) -> None:
    # Two same-named cookies at different paths coexist in the browser until
    # both are explicitly deleted. Django's cookie jar is keyed by name, so a
    # second delete_cookie() would replace the first: store the legacy morsel
    # under a separate jar key while keeping its real cookie name, and both
    # Set-Cookie headers reach the browser.
    response.delete_cookie(MOODLE_REMEMBER_COOKIE, path=REMEMBER_COOKIE_PATH)
    legacy = SimpleCookie()
    legacy[MOODLE_REMEMBER_COOKIE] = ""
    morsel = legacy[MOODLE_REMEMBER_COOKIE]
    morsel["path"] = LEGACY_REMEMBER_COOKIE_PATH
    morsel["max-age"] = 0
    morsel["expires"] = "Thu, 01 Jan 1970 00:00:00 GMT"
    response.cookies[f"{MOODLE_REMEMBER_COOKIE}_legacy"] = morsel


def _tokens(value: str | None) -> set:
    return {
        token.casefold()
        for token in re.split(r"[^\w]+|_", value or "")
        if token.strip()
    }


def name_matches_official(name: str | None, official: Official) -> bool:
    """Best-effort: does a typed ``?`` row name look like this official?

    Casefolded, punctuation-split token comparison in either direction, so
    "Mustermann, Max" as well as a bare "Mustermann" matches "Max Mustermann".
    Used for highlighting, the "Nur meine Einträge" filter and the list's
    reveal flag - never for authorization: a typed name proves nothing, so
    the write gate uses ``official_name_in_typed_name`` instead.
    """
    if not name:
        return False
    official_tokens = _tokens(f"{official.first_name} {official.last_name}")
    row_tokens = _tokens(name)
    if not official_tokens or not row_tokens:
        return False
    return official_tokens <= row_tokens or row_tokens <= official_tokens


def official_name_in_typed_name(name: str | None, official: Official) -> bool:
    """Authorization-grade check: all of the official's name tokens appear in
    the typed scorecard name.

    Unlike ``name_matches_official`` this never works in the reverse
    direction: a row typed just "Max" or just "Mustermann" cannot be taken
    over by every "Max Mustermann", and a near miss such as "Max Mustermann"
    vs "Max Mustermannsen" is rejected too.
    """
    if not name:
        return False
    official_tokens = _tokens(f"{official.first_name} {official.last_name}")
    row_tokens = _tokens(name)
    if not official_tokens or not row_tokens:
        return False
    return official_tokens <= row_tokens


def restore_moodle_session(request) -> RestoreResult:
    """Put the remembered official back into the session.

    Returns the restore result so the caller can rotate the cookie (or drop a
    cookie that no longer matches) exactly like the sign-up list does.
    """
    session_official_id = acting_official_id(request)
    if session_official_id is not None:
        return RestoreResult(
            official_id=session_official_id, cookie_value=None, matched=True
        )
    result = RememberMeService.restore(request.COOKIES.get(MOODLE_REMEMBER_COOKIE))
    if result.official_id is not None:
        # The cookie elevates an anonymous visitor to a logged-in official,
        # so rotate the key here as well as after a Moodle password login.
        sign_in_official(request, result.official_id)
    return result

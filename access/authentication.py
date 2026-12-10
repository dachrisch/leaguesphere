"""DRF authentication for a Moodle-only referee (R1-7, D16).

Referees sign in through Moodle, not Django: their session holds an acting
official (``officials.identity``) and no user. ``OfficialSessionAuthentication``
admits such a session as an actor with an ``official_id`` and no user, and
enforces CSRF exactly like ``SessionAuthentication``, because the credential is
the same session cookie.

Nothing uses it yet: the game-write views list it in R3-4. A request with a
signed-in Django user is left to ``SessionAuthentication`` (its actor carries the
session's official too, see ``core.authz.drf``).
"""

from dataclasses import dataclass

from django.contrib.auth.models import AnonymousUser
from drf_spectacular.authentication import SessionScheme
from rest_framework.authentication import SessionAuthentication

from officials.identity import acting_official_id


@dataclass(frozen=True)
class OfficialCredential:
    """``request.auth`` of a Moodle-session request: the acting official."""

    official_id: int


class OfficialSessionAuthentication(SessionAuthentication):
    """Authenticate a Moodle session without a Django user as its official."""

    def authenticate(self, request):
        django_request = request._request
        user = getattr(django_request, "user", None)
        if user is not None and user.is_authenticated:
            return None
        if not hasattr(django_request, "session"):
            return None
        official_id = acting_official_id(django_request)
        if official_id is None:
            return None
        self.enforce_csrf(request)
        return AnonymousUser(), OfficialCredential(official_id)


class OfficialSessionScheme(SessionScheme):
    """OpenAPI: the same session cookie as ``SessionAuthentication``."""

    target_class = OfficialSessionAuthentication
    name = "officialSessionCookie"

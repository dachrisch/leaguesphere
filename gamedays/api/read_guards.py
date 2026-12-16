"""The scorecard's read gates (R6-5, D30; R3-4's actor).

The field app reads two game objects before it can score: the deep link's
summary and the touchdown sheet's roster. Both were ``IsAuthenticated``, which
refuses a Moodle-only referee (D16) even though that referee may score the game
(D30). Here is the one extension of that rule — a signed-in Django account keeps
today's access, and the acting official is decided by ``game.score`` on the
game, the same right the scoring writes ask for.

Kept out of ``game_views``: the views module is at the source-size budget, and
this gate is reused by both reads.
"""

from rest_framework.exceptions import NotAuthenticated, PermissionDenied
from rest_framework.permissions import BasePermission

from core.authz import REFUSED_DETAIL, decide
from core.authz.drf import bound
from core.authz.views import record_denial, refusal
from gamedays.permissions import authz_actor


class AuthenticatedOrScorecardOfficial(BasePermission):
    """``IsAuthenticated``, or the acting official the scorecard reads for.

    A signed-in Django account reads the summary and the roster exactly as
    before; nobody else's access changes. A Moodle-only referee (an acting
    official, no Django user) reads them when they may score the game
    (``game.score``, D30) — the scorecard needs both before its first write.

    ``legacy`` is a thunk that answers ``False``: while ``scoring`` is *off* or
    in *shadow* the official is refused the status this view gave them before
    it knew their session — a 401, because for this view they were simply not
    authenticated. With the area *on* a referee without the right gets the
    shared 403, with ``{action, scope}`` where ``people`` offers an access
    request (R4-7, D34).
    """

    message = REFUSED_DETAIL
    action = "game.score"

    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            return True
        # The game is the object: an acting official is decided in
        # has_object_permission once the view has loaded it.
        return authz_actor(request).official_id is not None

    def has_object_permission(self, request, view, obj):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            return True

        actor, league = bound(request)
        consulted_legacy = False

        def legacy() -> bool:
            nonlocal consulted_legacy
            consulted_legacy = True
            return False

        if decide(actor, self.action, obj, league, legacy=legacy):
            return True
        if consulted_legacy:
            # off/shadow: exactly the answer such a request got before this
            # view took the official's session (a 401, not a permission 403).
            raise NotAuthenticated()
        record_denial(request, actor, self.action, obj, league)
        offered = refusal(actor, self.action, obj, league)
        if offered is not None:
            raise PermissionDenied({"detail": self.message, **offered})
        return False

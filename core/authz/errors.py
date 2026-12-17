"""Errors and the shared refusal text of the authorization kernel."""

from django.utils.translation import gettext_lazy as _

# One detail for every refused action (used by the game-write choke points in
# R3-4 and the access-request flow in R4-7). The scorecard's offline queue
# treats a 403 whose detail looks like an expired session as "sign in again"
# and pauses the whole queue (scorecard_v2 conflict.ts SESSION_DETAIL), so this
# text must never contain a session/login word; a test pins that.
REFUSED_DETAIL = _("core.authz.refused_detail")


class PolicyNotRegistered(RuntimeError):
    """``can()`` was called before any policy registered itself."""

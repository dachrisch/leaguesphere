"""The roster views' authorization gates (R3-1, R3-5, D51).

Split from ``roster/views.py`` to keep that module inside the source-size
budget. Every roster page declares one action here; the gates load the object
only when the rollout switch asks for it, so an area that is *off* costs no
extra query.
"""

from django.utils.functional import SimpleLazyObject

from core.authz import ON, mode_for, scopes_for
from core.authz.views import CanRequiredMixin, actor_for
from gamedays.models import Team


def lazy_team(team_id):
    """The team a roster page decides on, loaded only when the switch asks."""
    return SimpleLazyObject(lambda: Team.objects.filter(pk=team_id).first())


class RosterReadGate(CanRequiredMixin):
    """Declares `roster.read` for the roster pages.

    The pages are readable by everyone: names and pass numbers stay obfuscated
    for guests, so today's rule is `True` and the rollout switch keeps
    answering with it while the area is *off*.

    A team page names its team as the decided object, so a team-scoped grant
    (the shared team account, a personal team manager) reaches its own roster
    instead of being asked at league scope only. A page over many teams sets
    ``any_scope``: any ``roster.read`` scope opens it and the view masks what
    the reader may not see.
    """

    can_action = "roster.read"
    # No team of its own (team picker, transfer inbox): any roster.read scope.
    any_scope = False

    def legacy_check(self):
        return True

    def dispatch(self, request, *args, **kwargs):
        if self.any_scope and self.any_scope_allowed(request):
            # The scope set is the answer for a page without one object; skip
            # CanRequiredMixin's object-less decision.
            return super(CanRequiredMixin, self).dispatch(request, *args, **kwargs)
        return super().dispatch(request, *args, **kwargs)

    def any_scope_allowed(self, request):
        actor, league = actor_for(request)
        if mode_for(actor, self.can_action, None, league) != ON:
            return False
        scopes = scopes_for(actor, self.can_action)
        return bool(scopes.platform or scopes.league_ids or scopes.team_ids)

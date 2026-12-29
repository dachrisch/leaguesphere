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
    # Inboxes whose rows mask personal data per team/league stay readable for
    # every signed-in account; the row masking decides what they see.
    readable_by_signed_in = False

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
        if self.readable_by_signed_in and not actor.is_anonymous:
            return True
        if mode_for(actor, self.can_action, None, league) != ON:
            return False
        scopes = scopes_for(actor, self.can_action)
        return bool(scopes.platform or scopes.league_ids or scopes.team_ids)


class RowTeamObjectMixin:
    """``get_can_object`` for a page about one roster row: its team.

    ``test_func`` runs first (``UserPassesTestMixin``) and stores the row on
    ``row_attr``; the team is read only when the rollout switch asks.
    """

    row_attr = "playerlist"

    def get_can_object(self):
        return SimpleLazyObject(lambda: getattr(self, self.row_attr).team)


class TeamObjectMixin:
    """``get_can_object`` for a page whose ``test_func`` loaded the team."""

    team_attr = "team"

    def get_can_object(self):
        return SimpleLazyObject(lambda: getattr(self, self.team_attr))


class RosterRowGate(CanRequiredMixin):
    """Declares an action whose legacy answer is the view's own `test_func`.

    `test_func` is memoised on the view, so the gate and `UserPassesTestMixin`
    share one decision (and one set of lookups) per request. A row page names
    its team as the decided object (``get_can_object``), so a team-scoped grant
    reaches its own team; a page that is genuinely league-scope keeps the
    object-less decision it documents.
    """

    def legacy_check(self):
        return self.test_func()


class RosterEditGate(RosterRowGate):
    can_action = "roster.edit"


class RosterTransferGate(RosterRowGate):
    can_action = "transfer.approve"

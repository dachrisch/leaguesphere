"""Who may read match reports: ``matchreport.read`` (R3-9).

A league admin reads the reports of their own leagues, a ``SYSTEM_ADMIN``
every league's. The action sits in the platform ``misc`` area: while that
switch is off, staff read every report, as before, and the refusals stay
today's (the login redirect, the 403 page).
"""

from dataclasses import dataclass

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404
from django.utils.functional import SimpleLazyObject

from core.authz import OFF, ON, decide, mode_for, scopes_for, shadow_compare
from core.authz.views import CanRequiredMixin, actor_for
from gamedays.models import Gameday

ACTION = "matchreport.read"


class GamedayReportMixin(CanRequiredMixin):
    """One gameday's report: ``matchreport.read`` on that gameday.

    The gameday is loaded only when the kernel asks for it (*shadow*, *on*),
    so with the switch off a missing gameday answers as before (the staff
    check first, then the view's own 404).
    """

    can_action = "matchreport.read"

    def legacy_check(self):
        return bool(self.request.user.is_staff)

    def get_can_object(self):
        return SimpleLazyObject(
            lambda: get_object_or_404(Gameday, pk=self.kwargs["pk"])
        )


@dataclass(frozen=True)
class ReportPermissions:
    """What of one gameday's report its reader may see and do."""

    passchecks: bool  # player data and pass-check entries
    names: bool  # officials' own names, and the assign and unassign actions


def report_permissions(request, gameday) -> ReportPermissions:
    """Only readers of the report get here (``matchreport.read``); its
    pass-check and unmasked official sections are decided on their own
    actions, each answered by the legacy staff rule while its area is off."""
    actor = actor_for(request)[0]
    is_staff = bool(request.user.is_staff)
    names = decide(actor, "officials.read_unmasked", gameday, legacy=lambda: is_staff)
    passchecks = decide(actor, "passcheck.read", gameday, legacy=lambda: is_staff)
    return ReportPermissions(passchecks=passchecks, names=names)


class PasscheckReportMixin(GamedayReportMixin):
    """A gameday's pass-check player list: ``passcheck.read`` on the gameday
    (the pass-check data itself, decided by the ``rosters`` switch of the
    gameday's league); staff while it is off, as before."""

    can_action = "passcheck.read"


def compared_leagues(scopes, league):
    """The leagues a list's shadow comparison is recorded in: one decision per
    league whose reports the actor would see, so the comparator can name the
    grant that allows each (an LA's widening is then classified as intended
    instead of a league-less, unmatched one). A platform grant, or no grant at
    all, is one decision without a league (or in the active one)."""
    if scopes.platform or not scopes.league_ids:
        return [league]
    if league is not None:
        league_id = getattr(league, "pk", league)
        return [league_id] if league_id in scopes.league_ids else [league]
    return sorted(scopes.league_ids)


class LeagueReportsMixin(CanRequiredMixin):
    """The report lists: open to whoever holds ``matchreport.read`` in any
    league; ``report_league_ids()`` then narrows the list to those leagues.

    A list has no single object to ask ``can()`` about, so the switch is read
    with ``mode_for`` and the actor's scopes decide: *off* answers with the
    legacy rule (staff, every league); *shadow* answers the same and hands
    the comparison to the shadow comparator; *on* answers with the scopes.
    """

    can_action = "matchreport.read"
    _report_scopes = None
    _active_league = None

    def dispatch(self, request, *args, **kwargs):
        actor, league = actor_for(request)
        legacy = bool(request.user.is_staff)
        mode = mode_for(actor, ACTION, None, league)
        allowed = legacy
        if mode != OFF:
            scopes = scopes_for(actor, ACTION)
            new = scopes.platform or bool(scopes.league_ids)
            if mode == ON:
                allowed, self._report_scopes = new, scopes
                self._active_league = league
            else:
                for compared in compared_leagues(scopes, league):
                    shadow_compare(actor, ACTION, None, compared, legacy, new)
        if not allowed:
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            raise PermissionDenied
        # past the gate: the view itself, not CanRequiredMixin's second check
        return super(CanRequiredMixin, self).dispatch(request, *args, **kwargs)

    def report_league_ids(self):
        """The leagues whose reports the list shows; ``None`` for every league."""
        scopes = self._report_scopes
        if scopes is None:
            return None
        if self._active_league is not None:
            # an active league narrows the list, as it narrows can() (D19)
            league_id = getattr(self._active_league, "pk", self._active_league)
            if scopes.platform or league_id in scopes.league_ids:
                return frozenset({league_id})
            return frozenset()
        return None if scopes.platform else scopes.league_ids

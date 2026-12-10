"""The authorization touchpoint for ``passcheck`` (plan rev2 §5).

Every roster/transfer/passcheck choke point will call :func:`core.authz.decide`
with today's legacy check as the ``legacy`` thunk; the roster views and the
roster edit gate do so today, the transfer flow and the passcheck API move over
in their own phases. Built *off*: the legacy thunk decides now, the RBAC go-live
switches ``decide`` to ``can()``. ``passcheck`` imports ``core.authz`` only,
never ``access``.
"""

from core.authz import Actor, decide
from gamedays.service.team_permission import PermissionHelper


def roster_read_allowed(request, playerlist, league=None) -> bool:
    return decide(
        Actor(user=request.user),
        "roster.read",
        obj=playerlist,
        league=league,
        legacy=lambda: PermissionHelper.has_staff_or_user_permission(
            request, playerlist.team_id
        ),
    )


def roster_edit_allowed(request, playerlist, league=None) -> bool:
    return decide(
        Actor(user=request.user),
        "roster.edit",
        obj=playerlist,
        league=league,
        legacy=lambda: PermissionHelper.has_staff_or_user_permission(
            request, playerlist.team_id
        ),
    )


def roster_team_edit_allowed(request, team, league=None) -> bool:
    """``roster.edit`` at team scope, for writes that have no roster row yet.

    The season carry-over is the case: it creates rows, so there is no
    ``Playerlist`` to decide on.
    """
    return decide(
        Actor(user=request.user),
        "roster.edit",
        obj=team,
        league=league,
        legacy=lambda: PermissionHelper.has_staff_or_user_permission(request, team.pk),
    )


def transfer_release_allowed(request, playerlist, league=None) -> bool:
    return decide(
        Actor(user=request.user),
        "transfer.approve",
        obj=playerlist,
        league=league,
        legacy=lambda: PermissionHelper.has_staff_or_user_permission(
            request, playerlist.team_id
        ),
    )


def transfer_accept_allowed(request, new_team, league=None) -> bool:
    return decide(
        Actor(user=request.user),
        "transfer.approve",
        obj=new_team,
        league=league,
        legacy=lambda: request.user.is_staff,
    )


def transfer_league_allowed(request, league) -> bool:
    return decide(
        Actor(user=request.user),
        "transfer.approve",
        obj=None,
        league=league,
        legacy=lambda: request.user.is_staff,
    )


def passcheck_run_allowed(request, gameday, league=None) -> bool:
    return decide(
        Actor(user=request.user),
        "passcheck.run",
        obj=gameday,
        league=league,
        legacy=lambda: _may_write_roster(request.user, gameday),
    )


def _may_write_roster(user, gameday) -> bool:
    from passcheck.api.views import PasscheckRosterAPIView

    return PasscheckRosterAPIView._may_write_roster(user, gameday)

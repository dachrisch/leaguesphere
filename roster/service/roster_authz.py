"""Authorization touchpoints for the roster domain (plan rev3 §2 #18).

Every roster/transfer choke point decides through ``core.authz`` with today's
legacy check as the ``legacy`` thunk. The shared implementation of that legacy
check is ``PermissionHelper.has_staff_or_user_permission(request, team_id,
action)``: it already wraps ``decide()`` with the action and loads the team
lazily, so these helpers pass the action down instead of nesting a second
``decide()`` around it. Built *off*: the legacy check decides now, the RBAC
go-live switches ``decide`` to ``can()``. ``roster`` imports ``core.authz`` and
``gamedays``, never ``access``.

The split with ``passcheck`` is deliberate: roster owns ``roster.*`` and
``transfer.*``; passcheck keeps its own ``passcheck.run`` gate (and the
``_may_write_roster`` implementation behind it), because verifying a gameday is
verification's permission, not the roster's.
"""

from core.authz import Actor, decide
from gamedays.service.season import current_league_ids
from gamedays.service.team_permission import PermissionHelper


def roster_team_read_allowed(request, team_id) -> bool:
    return PermissionHelper.has_staff_or_user_permission(
        request, team_id, action="roster.read"
    )


def roster_read_allowed(request, playerlist, league=None) -> bool:
    return roster_team_read_allowed(request, playerlist.team_id)


def roster_edit_allowed(request, playerlist, league=None) -> bool:
    return PermissionHelper.has_staff_or_user_permission(
        request, playerlist.team_id, action="roster.edit"
    )


def roster_team_edit_allowed(request, team, league=None) -> bool:
    """``roster.edit`` at team scope, for writes that have no roster row yet.

    The season carry-over is the case: it creates rows, so there is no
    ``Playerlist`` to decide on.
    """
    return PermissionHelper.has_staff_or_user_permission(
        request, team.pk, action="roster.edit"
    )


def transfer_release_allowed(request, playerlist, league=None) -> bool:
    return PermissionHelper.has_staff_or_user_permission(
        request, playerlist.team_id, action="transfer.approve"
    )


def transfer_accept_allowed(request, new_team, league=None) -> bool:
    """The receiving side's decision right (D26, amended 2026-12-16).

    Since the owner decided that only a Liga-Admin completes a transfer, this
    gates the receiving team's remaining decision - rejecting - and the
    transfer inbox's name masking for that side. The receiving team is an
    ordinary ``Team`` row, so the shared helper decides it exactly like the
    sending side: staff, or the team's account.
    """
    return PermissionHelper.has_staff_or_user_permission(
        request, new_team.pk, action="transfer.approve"
    )


def transfer_league_allowed(request, league) -> bool:
    return decide(
        Actor(user=request.user),
        "transfer.approve",
        obj=None,
        league=league,
        legacy=lambda: request.user.is_staff,
    )


def roster_league_edit_allowed(request, league) -> bool:
    """``roster.edit`` at league scope, for rows without a team-only answer.

    The ban override/lift is the case: a Liga-Admin manages it, the team
    account does not. Built *off*, staff decides (the same legacy answer as the
    transfer override); with RBAC on, the league grant decides.
    """
    return decide(
        Actor(user=request.user),
        "roster.edit",
        obj=None,
        league=league,
        legacy=lambda: request.user.is_staff,
    )


def roster_player_markers_editable(request, team_id) -> bool:
    """Whether the actor may edit the sheet markers on this team's player."""
    league_ids = current_league_ids(team_id)
    if league_ids:
        return any(
            roster_league_edit_allowed(request, league_id) for league_id in league_ids
        )
    return roster_league_edit_allowed(request, None)

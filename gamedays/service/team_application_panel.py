"""Context of the gameday-detail application panel (#3251).

Kept out of ``gamedays/views.py`` (size budget) and behind a template tag, so
the detail page costs no extra query unless the gameday actually configured an
application window or an override.
"""

from core.authz import scopes_for
from core.authz.views import actor_for
from gamedays.service import team_application_service as service


def manageable_teams(request, gameday):
    """Eligible teams the signed-in actor may act for, with their status.

    The same gate as the write views: ``roster.edit`` scopes (team managers and
    team accounts on their team, league admins on the league). ``scopes_for``
    is the batch form of ``can`` -- one grants lookup, not one per team.
    """
    actor, _league = actor_for(request)
    scopes = scopes_for(actor, "roster.edit")
    teams = service.eligible_team_queryset(gameday)
    if not (scopes.platform or gameday.league_id in scopes.league_ids):
        teams = teams.filter(pk__in=scopes.team_ids)
    applied = service.applied_team_ids(gameday)
    return [{"team": team, "applied": team.pk in applied} for team in teams]


def panel_context(request, gameday) -> dict:
    """``{"show": False}`` unless configured; otherwise the window status."""
    if not (
        gameday.application_opens_at
        or gameday.application_closes_at
        or gameday.allow_teams_to_apply_override is not None
    ):
        return {"show": False}
    state = service.window_state(gameday)
    context = {
        "show": True,
        "gameday": gameday,
        "state": state,
        "is_open": state == service.OPEN,
        "opens_at": gameday.application_opens_at,
        "closes_at": gameday.application_closes_at,
    }
    if request is None or not request.user.is_authenticated:
        return context
    context["is_authenticated"] = request.user.is_authenticated
    context["my_teams"] = (
        manageable_teams(request, gameday) if context["is_open"] else []
    )
    return context

"""The permission-driven entry points of a gameday detail page (R6-3).

Kept out of ``gamedays/views.py`` so that module stays inside its size budget;
the decisions are the same ``menu_can`` calls the page uses.
"""

from core.authz import ON, can, decide, mode_for
from core.authz.menu import menu_can
from core.authz.views import actor_for
from gamedays.models import Gameday
from gamedays.service.league_readiness import missing_setup


def _decide_quietly(actor, action, obj=None, league=None, *, legacy) -> bool:
    """``decide()`` without a shadow comparison: an entry only announces what
    the page it opens decides (and records) itself."""
    if mode_for(actor, action, obj, league) == ON:
        return can(actor, action, obj, league)
    return bool(legacy())


def may_delete_gameday(request, gameday, ask=decide) -> bool:
    """What deleting needs besides ``gameday.edit``: a published gameday is not
    its author's to delete once ``gamedays`` is on (D36 covers drafts)."""
    return gameday.status == Gameday.STATUS_DRAFT or ask(
        actor_for(request)[0],
        "league.configure",
        gameday,
        legacy=lambda: True,  # the page's own check applied the old rule
    )


def panel_permissions(request, gameday) -> dict:
    """Entries of the admin panel whose page asks for more than ``gameday.edit``.

    Only for users who see the panel. Each repeats its page's decision:
    ``matchreport/authz.py`` and ``GamedayDeleteView``.
    """
    actor, league = actor_for(request)

    def staff():
        return request.user.is_staff

    return {
        "can_read_match_report": _decide_quietly(
            actor, "matchreport.read", gameday, league, legacy=staff
        ),
        "can_read_passcheck": _decide_quietly(
            actor, "passcheck.read", gameday, league, legacy=staff
        ),
        # what the league lacks for a matchday; each link has its own permission
        "missing_setup": missing_setup(request, [gameday.league], gameday.season).get(
            gameday.league_id, []
        ),
        "can_delete_gameday": may_delete_gameday(request, gameday, _decide_quietly),
    }


def detail_permissions(request, gameday, user) -> dict:
    """``show_admin_options``/``show_team_ids`` for one gameday detail page.

    ``gameday.edit`` (``is_staff`` while off) gates the admin card and the
    gameinfos button; ``team.manage`` for the gameday's league (``is_staff``
    while off) gates the Team-ID column of the included final table.
    """
    return {
        "show_admin_options": user.is_authenticated
        and menu_can(
            request,
            "gameday.edit",
            obj=gameday,
            legacy=lambda: user.is_staff,
        ),
        "show_team_ids": user.is_authenticated
        and menu_can(
            request,
            "team.manage",
            league=gameday.league,
            legacy=lambda: user.is_staff,
        ),
    }

"""The permission-driven entry points of a gameday detail page (R6-3).

Kept out of ``gamedays/views.py`` so that module stays inside its size budget;
the decisions are the same ``menu_can`` calls the page uses.
"""

from core.authz.menu import menu_can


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

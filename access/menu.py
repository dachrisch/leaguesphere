"""The "Rollen verwalten" menu entry (R4-1) and the "Liga-Verwaltung" entry (R4-3).

Shown only where the page would open: with ``AUTHZ_CONTEXT`` on (D49), for a
signed-in user who manages roles in a league or team whose ``people`` area is
*on*. While ``AUTHZ_CONTEXT`` is off it costs no query and adds nothing; while
every ``people`` row is *off* or in *shadow* it costs the cached rollout query
alone and adds nothing, so no page changes before the go-live.

``/league-admin/`` is gated by the same ``people`` area (D57, R4-3) and a
league-scoped league-admin/``team.manage`` grant; the route belongs to this PR,
so ``MenuItem.create`` can reverse ``access:league-admin`` here.
"""

from django.conf import settings
from django.utils.translation import gettext as _

from access.service.rollout import modes_for
from core.authz import ON
from core.base_menu import BaseMenu, MenuItem
from core.authz.views import actor_for

AREA = "people"


def _people_on(actor) -> set:
    """League ids whose ``people`` area is *on*."""
    return {
        int(scope_key.split(":", 1)[1])
        for (scope_key, area), mode in modes_for(actor).items()
        if area == AREA and mode == ON and scope_key.startswith("league:")
    }


def shows_entry(request) -> bool:
    user = getattr(request, "user", None)
    if not getattr(settings, "AUTHZ_CONTEXT", False) or user is None:
        return False
    if not user.is_authenticated:
        return False
    actor, _ = actor_for(request)
    switched_on = _people_on(actor)
    if not switched_on:
        return False
    from access import actions as catalogue
    from access.policy import grants_for
    from access.predicates import club_league_ids, current_leagues

    for held in grants_for(actor):
        if "people.manage" not in held.actions:
            continue
        if held.scope == catalogue.PLATFORM:
            return True
        if held.scope == catalogue.LEAGUE and held.league_id in switched_on:
            return True
        if held.scope == catalogue.TEAM:
            # like the pages: a team spanning several leagues follows the
            # lowest mode, so every one of them must be on
            leagues = current_leagues(actor, held.team_id)
            if leagues and leagues <= switched_on:
                return True
        if held.scope == catalogue.CLUB:
            leagues = club_league_ids(actor, held.club_id)
            if leagues and leagues <= switched_on:
                return True
    return False


class AccessMenu(BaseMenu):
    @classmethod
    def get_name(cls):
        return "Orga"

    def get_menu_items(self, request):
        items = []
        if shows_entry(request):
            items.append(
                MenuItem.create(
                    name=_("access.menu.rollen_verwalten"),
                    url="access-people",
                    key="access.menu.rollen_verwalten",
                )
            )
        if shows_league_admin_entry(request):
            items.append(
                MenuItem.create(
                    name=_("access.menu.liga_verwaltung"),
                    url="access:league-admin",
                    key="access.menu.liga_verwaltung",
                )
            )
        return items


def shows_league_admin_entry(request) -> bool:
    """The ``/league-admin/`` entry: the site's own gate (R4-3, D57)."""
    from access.league_admin import site_visible

    return site_visible(request)

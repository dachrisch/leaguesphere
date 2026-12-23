"""The public server-rendered venue map page (#3245)."""

from django.shortcuts import render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_safe

from core.authz import Actor, policy_registered, scopes_for
from gamedays.service.venue_map import (
    VenueMapFilters,
    build_venue_map_payload,
    load_venue_map_state,
    venue_map_filter_options,
)


def can_manage_venue_coverage(user) -> bool:
    """Admins (staff/system admin) and league admins maintain venue data.

    Club managers and everyone else do not see the coverage list; the club
    edit page remains the place to maintain a venue.
    """
    if not getattr(user, "is_authenticated", False):
        return False
    if getattr(user, "is_staff", False):
        return True
    if not policy_registered():
        return False
    scopes = scopes_for(Actor(user=user), "club.manage")
    return bool(scopes.platform or scopes.league_ids)


@require_safe
def venue_map_page(request):
    """Public venue map page at ``/venues/map/``.

    Anonymous, server-rendered HTML with the filter options and the initial
    marker/coverage payload; Leaflet and OpenStreetMap tiles are loaded from a
    CDN and the dynamic filters refresh through the read-only
    ``/api/venues/map/`` endpoint. No player data is exposed. The coverage
    list is only rendered for admins and league admins and links directly to
    the club edit form.
    """
    state = load_venue_map_state()
    initial_payload = build_venue_map_payload(state, VenueMapFilters())
    return render(
        request,
        "venues/map.html",
        {
            "filter_options": venue_map_filter_options(state),
            "initial_payload": initial_payload,
            "can_manage_venue_coverage": can_manage_venue_coverage(request.user),
            "ui_labels": {
                "missing_venue": _("gamedays.venue_map.reason_missing_venue"),
                "missing_coordinates": _(
                    "gamedays.venue_map.reason_missing_coordinates"
                ),
                "coverage_empty": _("gamedays.venue_map.coverage_empty"),
                "next_gameday": _("gamedays.venue_map.next_gameday"),
                "teams_heading": _("gamedays.venue_map.teams_heading"),
                "no_teams": _("gamedays.venue_map.no_teams"),
                "no_markers": _("gamedays.venue_map.no_markers"),
                "venue_heading": _("gamedays.venue_map.venue_heading"),
                "open_in_osm": _("gamedays.venue_map.open_in_osm"),
                "club_edit_url_template": reverse(
                    "club-edit", kwargs={"slug": "__club_slug__"}
                ),
            },
        },
    )


venue_map_page.public_read = True

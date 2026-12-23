"""The public server-rendered venue map page (#3245)."""

from django.shortcuts import render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_safe

from gamedays.service.venue_map import (
    VenueMapFilters,
    build_venue_map_payload,
    load_venue_map_state,
    venue_map_filter_options,
)


@require_safe
def venue_map_page(request):
    """Public venue map page at ``/venues/map/``.

    Anonymous, server-rendered HTML with the filter options and the initial
    marker/coverage payload; Leaflet and OpenStreetMap tiles are loaded from a
    CDN and the dynamic filters refresh through the read-only
    ``/api/venues/map/`` endpoint. No player data is exposed.
    """
    state = load_venue_map_state()
    initial_payload = build_venue_map_payload(state, VenueMapFilters())
    return render(
        request,
        "venues/map.html",
        {
            "filter_options": venue_map_filter_options(state),
            "initial_payload": initial_payload,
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
            },
        },
    )


venue_map_page.public_read = True

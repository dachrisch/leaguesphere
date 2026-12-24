"""Routes that used to answer with a 500, or changed the site on a GET."""

import pytest
from django.urls import NoReverseMatch, Resolver404, resolve, reverse


@pytest.mark.parametrize(
    "path",
    [
        "/api/gamedays.json",
        "/api/gamedays/1/designer-state.json",
        "/api/journey/events/stats.json",
        "/api/game-progress/.json",
        "/api/designer/templates/1/preview.json",
    ],
)
def test_the_api_has_no_format_suffix_routes(path):
    with pytest.raises(Resolver404):
        resolve(path)


def test_no_admin_link_cycles_the_maintenance_mode():
    with pytest.raises(NoReverseMatch):
        reverse("admin:cycle-scope")

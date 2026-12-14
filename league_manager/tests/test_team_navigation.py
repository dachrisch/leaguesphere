"""The team navigation must link to the roster list, not a retired URL name.

The roster pages moved out of passcheck in Phase R2. ``{% url ... as %}``
swallows the NoReverseMatch for the old ``passcheck-roster-list`` name, so the
Spieltage item silently disappeared from the nav instead of erroring.
"""

from django.template.loader import render_to_string
from django.test import SimpleTestCase
from django.urls import reverse


class TestTeamNavigation(SimpleTestCase):
    def test_the_spieltage_item_links_to_the_roster_list(self):
        html = render_to_string("team/team_navigation.html", {"team_id": 1})

        assert "Spieltage" in html
        assert reverse("roster-list", kwargs={"pk": 1}) in html

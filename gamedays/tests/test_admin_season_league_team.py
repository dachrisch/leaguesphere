from django.contrib import admin
from django.contrib.auth.models import User
from django.test import RequestFactory, SimpleTestCase

from gamedays.models import SeasonLeagueTeam


class SeasonLeagueTeamAdminActionTests(SimpleTestCase):
    """R2-1 removed ``duplicate_entry``: a copy of a row has the same season and
    league, which the unique constraint refuses (D8). The season rollover view
    replaces it."""

    def test_changelist_no_longer_offers_duplicate_entry(self):
        request = RequestFactory().get("/admin/gamedays/seasonleagueteam/")
        request.user = User(is_superuser=True, is_staff=True, is_active=True)
        model_admin = admin.site._registry[SeasonLeagueTeam]

        actions = model_admin.get_actions(request)

        self.assertNotIn("duplicate_entry", actions)
        self.assertIn("delete_selected", actions)

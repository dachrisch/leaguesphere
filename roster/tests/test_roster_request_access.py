"""R6-7 (D44): the roster page offers "Request access" instead of hiding the
roster actions - while the people area is on; with it off, as today."""

from django.test import TestCase, override_settings
from django.urls import reverse

from access.models import SYSTEM, Grant
from access.service.rollout import set_rollout
from gamedays.models import League, Season, SeasonLeagueTeam
from gamedays.tests.setup_factories.db_setup import DBSetup
from roster.constants import ROSTER_LIST
from gamedays.tests.setup_factories.urls import team_page
from roster.tests.setup_factories.db_setup_roster import DbSetupRoster


@override_settings(AUTHZ_CONTEXT=True)
class RosterRequestAccessTest(TestCase):
    def setUp(self):
        self.team, _, _, _ = DbSetupRoster.create_playerlist_for_team()
        self.league = League.objects.create(name="League")
        row = SeasonLeagueTeam.objects.create(
            season=Season.objects.create(name="2030"), league=self.league
        )
        row.teams.add(self.team)
        set_rollout(league=self.league, area="people", mode="on")

    def page(self, user):
        self.client.force_login(user)
        response = self.client.get(team_page(self.team))
        return response.content.decode()

    # query-assertion-exempt: template content; the page's cost is the view's, counted in test_views
    def test_a_missing_action_offers_the_request(self):
        body = self.page(DBSetup().create_new_user("plain", is_staff=False))
        assert 'id="request-access"' in body
        assert f"action=roster.edit&amp;scope=team%3A{self.team.pk}" in body
        assert "Person hinzufügen" not in body

    # query-assertion-exempt: template content; the page's cost is the view's, counted in test_views
    def test_a_held_action_shows_the_action_not_the_link(self):
        set_rollout(league=self.league, area="rosters", mode="on")
        user = DBSetup().create_new_user("personal-tm", is_staff=False)
        Grant.objects.grant(user, preset="TEAM_MANAGER", team=self.team, by=SYSTEM)
        body = self.page(user)
        assert 'id="request-access"' not in body
        assert "Person hinzufügen" in body

    # query-assertion-exempt: template content; the page's cost is the view's, counted in test_views
    def test_with_the_people_area_off_the_page_is_as_today(self):
        set_rollout(league=self.league, area="people", mode="off")
        body = self.page(DBSetup().create_new_user("plain", is_staff=False))
        assert 'id="request-access"' not in body
        assert "Person hinzufügen" not in body
        body = self.page(DBSetup().create_new_user("staff", is_staff=True))
        assert 'id="request-access"' not in body
        assert "Person hinzufügen" in body

    # query-assertion-exempt: template content; the page's cost is the view's, counted in test_views
    def test_a_holder_gets_no_offer_while_the_rosters_area_is_off(self):
        # the right is held, but the rosters area is off: today's page decides
        user = DBSetup().create_new_user("personal-tm", is_staff=False)
        Grant.objects.grant(user, preset="TEAM_MANAGER", team=self.team, by=SYSTEM)
        body = self.page(user)
        assert 'id="request-access"' not in body
        assert "Person hinzufügen" not in body

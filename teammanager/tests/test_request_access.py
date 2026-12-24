"""R6-7 (D44): the roster page offers "Request access" instead of hiding an
action the user lacks - while the people area is on; with it off, as today."""

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from access.models import SYSTEM, Grant
from access.service.rollout import set_rollout
from gamedays.models import (
    Association,
    League,
    Permissions,
    Season,
    SeasonLeagueTeam,
    Team,
    UserPermissions,
    UserProfile,
)


class TeamdetailRequestAccessTest(TestCase):
    def setUp(self):
        association = Association.objects.create(abbr="ASSOC", name="Association")
        self.team = Team.objects.create(
            name="Team",
            description="Team Description",
            location="Nuremberg",
            association=association,
        )
        self.league = League.objects.create(name="League")
        row = SeasonLeagueTeam.objects.create(
            season=Season.objects.create(name="2030"), league=self.league
        )
        row.teams.add(self.team)
        self.url = reverse("teamdetail", kwargs={"team_id": self.team.pk})

    def member(self, username):
        user = User.objects.create_user(username=username, password="pw")
        UserProfile.objects.create(user=user, team=self.team)
        return user

    def legacy_manager(self, username):
        user = self.member(username)
        permission, _ = Permissions.objects.get_or_create(name="Teammanager")
        UserPermissions.objects.create(
            permission=permission, user=UserProfile.objects.get(user=user)
        )
        return user

    def page(self, user):
        self.client.force_login(user)
        return self.client.get(self.url).content.decode()

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: template content; the page's cost is counted in test_teamdetail_button
    def test_a_missing_action_offers_the_request(self):
        set_rollout(league=self.league, area="people", mode="on")
        body = self.page(self.member("member"))
        assert 'id="request-access"' in body
        assert f"action=roster.edit&amp;scope=team%3A{self.team.pk}" in body
        assert "Bearbeiten" not in body.split("<table")[0]  # no action button

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: template content; the page's cost is counted in test_teamdetail_button
    def test_a_held_action_shows_the_action_not_the_link(self):
        set_rollout(league=self.league, area="people", mode="on")
        set_rollout(league=self.league, area="rosters", mode="on")
        user = self.member("personal-tm")
        Grant.objects.grant(user, preset="TEAM_MANAGER", team=self.team, by=SYSTEM)
        body = self.page(user)
        assert 'id="request-access"' not in body
        assert 'value="+ Hinzufügen"' in body

    # query-assertion-exempt: template content; the page's cost is counted in test_teamdetail_button
    def test_the_legacy_holder_keeps_the_buttons(self):
        body = self.page(self.legacy_manager("legacy-tm"))
        assert 'id="request-access"' not in body
        assert 'value="+ Hinzufügen"' in body

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: template content; the page's cost is counted in test_teamdetail_button
    def test_with_the_people_area_off_the_page_is_as_today(self):
        set_rollout(league=self.league, area="people", mode="off")
        body = self.page(self.member("member"))
        assert 'id="request-access"' not in body
        assert 'value="+ Hinzufügen"' not in body

    @override_settings(AUTHZ_CONTEXT=True)
    # query-assertion-exempt: template content; the page's cost is counted in test_teamdetail_button
    def test_a_holder_gets_no_offer_while_the_rosters_area_is_off(self):
        # the right is held, but the rosters area is off: today's page decides,
        # so no offer is made for something the user already holds
        set_rollout(league=self.league, area="people", mode="on")
        set_rollout(league=self.league, area="rosters", mode="off")
        user = self.member("personal-tm")
        Grant.objects.grant(user, preset="TEAM_MANAGER", team=self.team, by=SYSTEM)
        body = self.page(user)
        assert 'id="request-access"' not in body
        assert 'value="+ Hinzufügen"' not in body  # today's answer: no legacy right

"""Issue #3423, bug 7: missing league setup is named before the matchday."""

from bs4 import BeautifulSoup
from django.contrib.auth.models import Permission
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from gamedays.constants import LEAGUE_GAMEDAY_DETAIL, LEAGUE_SEASON_LEAGUE_SETUP
from gamedays.service.league_readiness import missing_setup
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import (
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
    UserFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from league_table.models import LeagueSeasonConfig
from passcheck.tests.setup_factories.factories_passcheck import EligibilityRuleFactory

RULE_HINT = "Es fehlt eine eindeutige Spielberechtigung"
CONFIG_HINT = "Es fehlt die Liga-Saison-Konfiguration"
RULE_URL = "admin:passcheck_eligibilityrule_add"
CONFIG_URL = "admin:league_table_leagueseasonconfig_add"


def add_rule(league, *eligible_in):
    return EligibilityRuleFactory(
        league=league,
        eligible_in=eligible_in or [league],
        max_gamedays=3,
        minimum_player_strength=0,
    )


class ReadinessBase(TestCase):
    def login(self, *permissions, is_staff=True):
        user = UserFactory(is_staff=is_staff)
        user.user_permissions.add(*Permission.objects.filter(codename__in=permissions))
        self.client.force_login(user)

    def login_admin(self):
        self.login("add_eligibilityrule", "add_leagueseasonconfig")

    def hints(self, name, pk):
        """The hints of a page: ``[(text, link or None), ...]``."""
        pin_request_path_caches()
        response = self.client.get(reverse(name, args=[pk]), HTTP_ACCEPT_LANGUAGE="de")
        self.assertEqual(response.status_code, 200)
        self.soup = BeautifulSoup(response.content.decode(), "html.parser")
        return [
            (" ".join(node.p.get_text(" ").split()), node.a and node.a["href"])
            for node in self.soup.select("[data-league-readiness]")
        ]


class TestSeasonSetup(ReadinessBase):
    def setUp(self):
        self.season = SeasonFactory(name="2041")
        self.league = LeagueFactory(name="New League")
        SeasonLeagueTeamFactory(
            season=self.season, league=self.league, teams=[TeamFactory(name="A")]
        )

    def page(self):
        return self.hints(LEAGUE_SEASON_LEAGUE_SETUP, self.season.pk)

    def test_names_both_gaps_with_prefilled_links(self):
        self.login_admin()
        with self.assertNumQueries(15):
            rule, config = self.page()
        self.assertIn(RULE_HINT, rule[0])
        self.assertEqual(
            rule[1],
            f"{reverse(RULE_URL)}?league={self.league.pk}&eligible_in={self.league.pk}",
        )
        self.assertIn(CONFIG_HINT, config[0])
        self.assertEqual(
            config[1],
            f"{reverse(CONFIG_URL)}?league={self.league.pk}&season={self.season.pk}",
        )

    def test_staff_who_may_not_add_them_read_the_reason_without_a_link(self):
        self.login()
        with self.assertNumQueries(15):
            hints = self.page()
        self.assertEqual([link for _, link in hints], [None, None])

    def test_a_league_that_is_set_up_has_no_hint(self):
        self.login_admin()
        add_rule(self.league)
        LeagueSeasonConfig.objects.create(league=self.league, season=self.season)
        with self.assertNumQueries(13):
            self.assertEqual(self.page(), [])

    def test_leagues_without_teams_are_not_asked(self):
        self.login_admin()
        SeasonLeagueTeamFactory(season=SeasonFactory(name="2042"), league=self.league)
        empty = SeasonFactory(name="2043")
        with self.assertNumQueries(10):
            hints = self.hints(LEAGUE_SEASON_LEAGUE_SETUP, empty.pk)
        self.assertEqual(hints, [])

    def test_the_query_count_is_flat(self):
        self.login_admin()
        with CaptureQueriesContext(connection) as small:
            self.assertEqual(len(self.page()), 2)
        for index in range(5):
            SeasonLeagueTeamFactory(
                season=self.season,
                league=LeagueFactory(name=f"League {index}"),
                teams=[TeamFactory(name=f"Team {index}")],
            )
        with self.assertNumQueries(len(small)):
            self.assertEqual(len(self.page()), 12)


class TestGamedayPanel(ReadinessBase):
    def setUp(self):
        self.gameday = DBSetup().g62_qualify_finished()

    def page(self):
        return self.hints(LEAGUE_GAMEDAY_DETAIL, self.gameday.pk)

    def test_the_manage_panel_names_the_gaps_to_staff(self):
        self.login_admin()
        with self.assertNumQueries(25):
            hints = self.page()
        self.assertEqual(len(hints), 2)
        self.assertEqual(
            len(self.soup.select("#gameday-manage [data-league-readiness]")), 2
        )

    def test_guests_neither_see_nor_pay_for_it(self):
        with self.assertNumQueries(13):
            self.assertEqual(self.page(), [])


class TestRuleGap(TestCase):
    """The same rule as the pass check: exactly one, eligible in the league."""

    def gap_kinds(self, league, queries):
        class Request:
            user = UserFactory(username="reader")

        season = SeasonFactory(name="2041")
        LeagueSeasonConfig.objects.get_or_create(league=league, season=season)
        with self.assertNumQueries(queries):
            gaps = missing_setup(Request, [league], season)
        return [gap["kind"] for gap in gaps.get(league.pk, [])]

    # query-assertion-exempt: the call's count is asserted in gap_kinds()
    def test_a_rule_for_another_league_only_does_not_count(self):
        league = LeagueFactory(name="New League")
        add_rule(league, LeagueFactory(name="Other League"))
        self.assertEqual(self.gap_kinds(league, 5), ["eligibility_rule"])
        add_rule(league)
        self.assertEqual(self.gap_kinds(league, 2), [])
        add_rule(league)
        self.assertEqual(self.gap_kinds(league, 2), ["eligibility_rule"])

    def test_no_league_costs_no_query(self):
        with self.assertNumQueries(0):
            self.assertEqual(missing_setup(None, [], None), {})

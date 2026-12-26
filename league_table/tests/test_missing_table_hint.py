"""Issue #3423, bug 6: a new season's league gets a table, or says why not."""

from http import HTTPStatus

from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse

from gamedays.models import Gameinfo, Gameresult, SeasonLeagueTeam
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    LeagueFactory,
    SeasonFactory,
    TeamFactory,
    UserFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from league_table.api.etag import standing_state_parts
from league_table.constants import (
    LEAGUE_TABLE_OVERALL_TABLE_BY_LEAGUE,
    LEAGUE_TABLE_OVERALL_TABLE_BY_SLUG_AND_LEAGUE,
)
from league_table.forms import LeagueSeasonConfigForm
from league_table.models import LeagueRulesetTieBreak, LeagueSeasonConfig
from league_table.service.datatypes import LeagueConfig
from league_table.service.league_table_service import LeagueTableService
from league_table.tests.setup_factories.factories_leaguetable import (
    LeagueSeasonConfigFactory,
    TieBreakStepFactory,
)

HINT = "Liga-Saison-Konfiguration"
FAN_TEXT = "Tabelle wurde noch nicht erstellt."


def assign_teams(season, league, *names):
    teams = [TeamFactory(name=name, description=name) for name in names]
    SeasonLeagueTeam.objects.create(season=season, league=league).teams.add(*teams)
    return teams


class TestEmptyLeaguesForLeaguePoints(TestCase):
    """An empty ``leagues_for_league_points`` means the config's own league."""

    def setUp(self):
        self.config = LeagueSeasonConfigFactory()
        LeagueRulesetTieBreak.objects.create(
            ruleset=self.config.ruleset,
            step=TieBreakStepFactory(key="win_quotient"),
            order=0,
        )
        self.home, self.away = assign_teams(
            self.config.season, self.config.league, "Home", "Away"
        )
        game = GameinfoFactory(
            gameday=GamedayFactory(
                season=self.config.season, league=self.config.league
            ),
            status=Gameinfo.STATUS_COMPLETED,
        )
        for team, scored, conceded in ((self.home, 20, 6), (self.away, 6, 20)):
            Gameresult.objects.create(
                gameinfo=game,
                team=team,
                fh=scored,
                sh=0,
                pa=conceded,
                isHome=team is self.home,
            )

    def standing(self):
        return LeagueTableService(self.config).get_standing()

    def test_the_own_league_is_ranked(self):
        with self.assertNumQueries(10):
            table = self.standing()
        self.assertEqual(list(table["team_id"]), [self.home.pk, self.away.pk])

    def test_naming_the_own_league_costs_and_ranks_the_same(self):
        implicit = self.standing()
        self.config.leagues_for_league_points.add(self.config.league)
        with self.assertNumQueries(10):
            explicit = self.standing()
        self.assertEqual(
            implicit.to_dict(orient="records"), explicit.to_dict(orient="records")
        )

    def test_configured_leagues_replace_the_own_league(self):
        other = LeagueFactory(name="Other League")
        self.config.leagues_for_league_points.add(other)
        with self.assertNumQueries(5):
            league_config = LeagueConfig.from_league_season_config(self.config)
        self.assertEqual(league_config.leagues_for_league_points_ids, [other.pk])

    def test_no_teams_still_means_no_table(self):
        SeasonLeagueTeam.objects.all().delete()
        with self.assertNumQueries(6):
            table = self.standing()
        self.assertTrue(table.empty)

    def test_a_ruleset_without_steps_means_no_table(self):
        LeagueRulesetTieBreak.objects.all().delete()
        with self.assertNumQueries(7):
            table = self.standing()
        self.assertTrue(table.empty)

    def test_a_team_edit_changes_the_etag_parts(self):
        before = standing_state_parts([self.config])
        self.home.description = "Home Renamed"
        self.home.save()
        with self.assertNumQueries(4):
            after = standing_state_parts([self.config])
        self.assertNotEqual(before, after)

    def test_the_form_explains_the_empty_field(self):
        with self.assertNumQueries(0):
            help_text = str(
                LeagueSeasonConfigForm.base_fields[
                    "leagues_for_league_points"
                ].help_text
            )
        self.assertIn("Leer = nur diese Liga", help_text)


class TestMissingConfigHint(TestCase):
    """Without a config fans get the plain text, whoever may fix it the way."""

    def setUp(self):
        self.league = LeagueFactory(name="New League")
        self.season = SeasonFactory(name="2041")
        self.url = reverse(
            LEAGUE_TABLE_OVERALL_TABLE_BY_SLUG_AND_LEAGUE,
            kwargs={"league": self.league.slug, "season": self.season.slug},
        )
        self.add_url = reverse("admin:league_table_leagueseasonconfig_add")
        self.client.get(self.url)  # warms the page's own caches
        pin_request_path_caches()

    def login(self, *permissions, **kwargs):
        user = UserFactory(**kwargs)
        user.user_permissions.add(*Permission.objects.filter(codename__in=permissions))
        self.client.force_login(user)

    def test_anonymous_fans_get_the_plain_text_without_an_extra_query(self):
        with self.assertNumQueries(3):  # the config, its seasons, the menu's leagues
            response = self.client.get(self.url)
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertContains(response, FAN_TEXT)
        self.assertNotContains(response, HINT)

    def test_a_plain_user_gets_no_hint(self):
        self.login(is_staff=False)
        with self.assertNumQueries(6):
            response = self.client.get(self.url)
        self.assertNotContains(response, HINT)

    def test_staff_get_the_reason_and_a_prefilled_link(self):
        self.login("add_leagueseasonconfig", is_staff=True)
        with self.assertNumQueries(10):
            response = self.client.get(self.url)
        self.assertContains(response, HINT)
        self.assertContains(
            response,
            f"{self.add_url}?league={self.league.pk}&amp;season={self.season.pk}",
        )

    def test_staff_without_the_add_permission_get_the_reason_only(self):
        self.login(is_staff=True)
        with self.assertNumQueries(10):
            response = self.client.get(self.url)
        self.assertContains(response, HINT)
        self.assertNotContains(response, self.add_url)

    def test_the_league_page_without_a_season_prefills_the_league(self):
        self.login("add_leagueseasonconfig", is_staff=True)
        url = reverse(
            LEAGUE_TABLE_OVERALL_TABLE_BY_LEAGUE, kwargs={"league": self.league.slug}
        )
        with self.assertNumQueries(9):
            response = self.client.get(url)
        self.assertContains(response, f'{self.add_url}?league={self.league.pk}"')

    def test_an_unknown_season_or_league_is_not_called_unconfigured(self):
        self.login("add_leagueseasonconfig", is_staff=True)
        for league, season, queries in (
            ("no-such-league", self.season.slug, 6),
            (self.league.slug, "no-such-season", 7),
        ):
            url = reverse(
                LEAGUE_TABLE_OVERALL_TABLE_BY_SLUG_AND_LEAGUE,
                kwargs={"league": league, "season": season},
            )
            with self.subTest(league=league, season=season):
                with self.assertNumQueries(queries):
                    response = self.client.get(url)
                self.assertContains(response, FAN_TEXT)
                self.assertNotContains(response, HINT)

    def test_no_hint_once_the_config_exists(self):
        # its own ruleset: the shared default comes from a migration
        LeagueSeasonConfigFactory(league=self.league, season=self.season)
        self.login("add_leagueseasonconfig", is_staff=True)
        with self.assertNumQueries(12):
            response = self.client.get(self.url)
        self.assertContains(response, FAN_TEXT)
        self.assertNotContains(response, HINT)

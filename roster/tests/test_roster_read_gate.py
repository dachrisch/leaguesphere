"""The roster read gate decides ``roster.read`` on the page's team (M2).

A team-scoped grant (``TEAM_ACCOUNT``/``TEAM_MANAGER``) reached the roster
pages only at league scope before: ``RosterReadGate`` had no object, so the
kernel was asked with ``obj=None`` and never consulted the team grant. These
tests pin the team object for the team pages, keep league grants and the
legacy (area off) behaviour, and record the scope choice of the pages that
have no team of their own (team picker, transfer inbox, pass-number inbox).
"""

from datetime import date
from http import HTTPStatus

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import OFF, ON
from gamedays.service.team_repository_service import TeamRepositoryService
from gamedays.tests.setup_factories.factories import SeasonFactory
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from roster.constants import (
    ROSTER_LIST,
    ROSTER_LIST_FOR_ALL_TEAMS,
    ROSTER_LIST_FOR_SEASON,
    ROSTER_LIST_FOR_YEAR,
    ROSTER_PASS_NUMBER_LIST,
    ROSTER_PLAYER_DETAIL_SEASON,
    ROSTER_PLAYER_GAMES_LIST,
    ROSTER_PLAYER_HISTORY,
    ROSTER_TRANSFER_LIST,
)
from roster.tests.setup_factories.factories_roster import (
    PlayerFactory,
    PlayerlistFactory,
)


def team_page(team, season=None):
    if season is None:
        return reverse(
            "club-team-dashboard", kwargs={"slug": team.club.slug, "pk": team.pk}
        )
    return reverse(
        "club-team-dashboard-season",
        kwargs={"slug": team.club.slug, "pk": team.pk, "season_id": season.pk},
    )


@override_settings(AUTHZ_CONTEXT=True)
class RosterReadGateTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()  # league A holds X and Y, league B holds Z
        cls.entry_x = PlayerlistFactory(team=cls.w.x, season=cls.w.season)
        cls.entry_y = PlayerlistFactory(team=cls.w.y, season=cls.w.season)
        cls.team_x = cls.w.user_with("team-x", preset="TEAM_ACCOUNT", team=cls.w.x).user
        cls.la_a = cls.w.user_with("la-a", preset="LEAGUE_ADMIN", league=cls.w.a).user
        cls.outsider = User.objects.create_user("outsider")

    def setUp(self):
        set_rollout(league="all", area="rosters", mode=ON)

    def login(self, user, league=None):
        self.client.force_login(user)
        session = self.client.session
        session["active_league"] = (league or self.w.a).pk
        session.save()
        pin_request_path_caches()

    def team_picker(self):
        # the picker's team list lives in a process-wide cache: warm it so the
        # count does not depend on which test ran before this one
        TeamRepositoryService.get_all_teams()
        return reverse(ROSTER_LIST_FOR_ALL_TEAMS)

    # query-assertion-exempt: page content outcome; the public team page budget is pinned in teammanager test_team_dashboard
    def test_a_team_grant_reads_its_own_team_roster(self):
        self.login(self.team_x)
        response = self.client.get(team_page(self.w.x))
        assert response.status_code == HTTPStatus.OK

    # query-assertion-exempt: page content outcome; the public team page budget is pinned in teammanager test_team_dashboard
    def test_a_team_grant_gets_the_public_masked_page_of_another_team(self):
        self.login(self.team_x)
        response = self.client.get(team_page(self.w.y))
        assert response.status_code == HTTPStatus.OK
        assert "Passnummer" not in response.content.decode()

    # query-assertion-exempt: page content outcome; the public team page budget is pinned in teammanager test_team_dashboard
    def test_a_league_grant_reads_the_leagues_team(self):
        self.login(self.la_a)
        response = self.client.get(team_page(self.w.x))
        assert response.status_code == HTTPStatus.OK

    # query-assertion-exempt: page content outcome; the public team page budget is pinned in teammanager test_team_dashboard
    def test_no_grant_gets_the_public_masked_page_when_the_area_is_on(self):
        self.login(self.outsider)
        response = self.client.get(team_page(self.w.x))
        assert response.status_code == HTTPStatus.OK
        assert "Passnummer" not in response.content.decode()

    # query-assertion-exempt: page content outcome; the public team page budget is pinned in teammanager test_team_dashboard
    def test_the_public_page_stays_when_the_area_is_off(self):
        set_rollout(league="all", area="rosters", mode=OFF)
        self.login(self.outsider)
        response = self.client.get(team_page(self.w.x))
        assert response.status_code == HTTPStatus.OK

    # query-assertion-exempt: page content outcome; the public team page budget is pinned in teammanager test_team_dashboard
    def test_an_anonymous_read_stays_when_the_area_is_off(self):
        set_rollout(league="all", area="rosters", mode=OFF)
        response = self.client.get(team_page(self.w.x))
        assert response.status_code == HTTPStatus.OK

    # query-assertion-exempt: page content outcome; the public team page budget is pinned in teammanager test_team_dashboard
    def test_the_season_roster_decides_on_the_same_team(self):
        self.login(self.team_x)
        response = self.client.get(team_page(self.w.x, self.w.season))
        assert response.status_code == HTTPStatus.OK

    # query-assertion-exempt: a redirect only; the public team page budget is pinned in teammanager test_team_dashboard
    def test_the_year_redirect_decides_on_the_team(self):
        self.login(self.team_x)
        response = self.client.get(
            reverse(
                ROSTER_LIST_FOR_YEAR,
                kwargs={"pk": self.w.x.pk, "season": 2030},
            )
        )
        assert response.status_code == HTTPStatus.MOVED_PERMANENTLY
        assert response.url == team_page(self.w.x, self.w.season)

    def test_the_player_history_decides_on_the_players_team(self):
        self.login(self.team_x)
        with self.assertNumQueries(12):
            own = self.client.get(
                reverse(ROSTER_PLAYER_HISTORY, kwargs={"pk": self.entry_x.pk})
            )
        with self.assertNumQueries(12):
            other = self.client.get(
                reverse(ROSTER_PLAYER_HISTORY, kwargs={"pk": self.entry_y.pk})
            )
        assert own.status_code == HTTPStatus.OK
        assert other.status_code == HTTPStatus.FORBIDDEN

    # query-assertion-exempt: the retired games list only redirects and its auth/menu count depends on caches warmed by test order (6-16); the page budget is pinned in test_player_detail.py
    def test_the_player_games_list_decides_on_the_players_team(self):
        self.login(self.team_x)
        own = self.client.get(
            reverse(ROSTER_PLAYER_GAMES_LIST, kwargs={"pk": self.entry_x.pk})
        )
        other = self.client.get(
            reverse(ROSTER_PLAYER_GAMES_LIST, kwargs={"pk": self.entry_y.pk})
        )
        assert own.status_code == HTTPStatus.FOUND
        assert other.status_code == HTTPStatus.FORBIDDEN

    def test_the_player_detail_page_decides_on_the_seasons_team(self):
        self.login(self.team_x)
        player = PlayerFactory()
        PlayerlistFactory(
            team=self.w.x,
            player=player,
            season=self.w.season,
            joined_on=date(2029, 1, 1),
            left_on=date(2030, 12, 31),
        )
        PlayerlistFactory(
            team=self.w.y,
            player=player,
            season=SeasonFactory(name="2031"),
            joined_on=date(2031, 1, 1),
        )
        # 15: the permission helper's name-history alias lookup (#3266) plus
        # the team dashboard's extra lookup on top of the page itself.
        with self.assertNumQueries(15):
            response = self.client.get(
                reverse(
                    ROSTER_PLAYER_DETAIL_SEASON,
                    kwargs={
                        "player_id": player.pk,
                        "season_slug": self.w.season.slug,
                    },
                )
            )
        assert response.status_code == HTTPStatus.OK

    # query-assertion-exempt: a missing row is one lookup before the 404 and the count depends on auth caches warmed by test order
    def test_the_player_games_list_404s_for_a_missing_row(self):
        self.login(self.team_x)
        response = self.client.get(
            reverse(ROSTER_PLAYER_GAMES_LIST, kwargs={"pk": 99999})
        )
        assert response.status_code == HTTPStatus.NOT_FOUND

    def test_the_team_picker_is_open_to_any_roster_scope(self):
        self.login(self.team_x)
        url = self.team_picker()
        # the picker's list is cached now: the measured request reads no teams
        with self.assertNumQueries(6):
            response = self.client.get(url)
        assert response.status_code == HTTPStatus.OK

    def test_the_team_picker_still_refuses_a_grantless_actor_when_on(self):
        self.login(self.outsider)
        url = self.team_picker()
        with self.assertNumQueries(8):
            response = self.client.get(url)
        assert response.status_code == HTTPStatus.FORBIDDEN

    def test_the_team_picker_keeps_the_legacy_read_when_off(self):
        set_rollout(league="all", area="rosters", mode=OFF)
        self.login(self.outsider)
        url = self.team_picker()
        with self.assertNumQueries(4):
            response = self.client.get(url)
        assert response.status_code == HTTPStatus.OK

    def test_the_transfer_inbox_is_open_to_a_team_grant(self):
        self.login(self.team_x)
        with self.assertNumQueries(7):
            response = self.client.get(reverse(ROSTER_TRANSFER_LIST))
        assert response.status_code == HTTPStatus.OK

    def test_the_transfer_inbox_is_open_to_a_league_grant(self):
        self.login(self.la_a)
        with self.assertNumQueries(7):
            response = self.client.get(reverse(ROSTER_TRANSFER_LIST))
        assert response.status_code == HTTPStatus.OK

    def test_the_transfer_inbox_refuses_a_grantless_actor_when_on(self):
        self.login(self.outsider)
        with self.assertNumQueries(8):
            response = self.client.get(reverse(ROSTER_TRANSFER_LIST))
        assert response.status_code == HTTPStatus.FORBIDDEN

    def test_the_transfer_inbox_keeps_the_legacy_read_when_off(self):
        set_rollout(league="all", area="rosters", mode=OFF)
        self.login(self.outsider)
        with self.assertNumQueries(5):
            response = self.client.get(reverse(ROSTER_TRANSFER_LIST))
        assert response.status_code == HTTPStatus.OK

    def test_the_pass_number_inbox_is_league_scope(self):
        self.login(self.la_a)
        with self.assertNumQueries(7):
            response = self.client.get(reverse(ROSTER_PASS_NUMBER_LIST))
        assert response.status_code == HTTPStatus.OK

    def test_the_pass_number_inbox_refuses_a_team_grant(self):
        # the inbox lists every team's requests: one team's grant must not
        # open it (the team reaches its own request through the roster row)
        self.login(self.team_x)
        with self.assertNumQueries(9):
            response = self.client.get(reverse(ROSTER_PASS_NUMBER_LIST))
        assert response.status_code == HTTPStatus.FORBIDDEN

"""R3-5: the pass-check API through the kernel (R71, D35, D30, D26).

World (``access.tests.world``): league A holds X and Y, league B holds Z.
On the gameday ``gd`` (league A) g1 is officiated by X (Y vs Z) and g2 by Y
(X vs Z); ``other_gd`` (A, same date) has g_other officiated by X (Y vs Z);
``gd_b`` (league B) has g_b officiated by Z (X vs Y).
"""

import datetime
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from access import shadow
from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import OFF, ON, SHADOW, Actor, can, decide
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from passcheck.api.urls import (
    API_PASSCHECK_GAMES_STATUS,
    API_PASSCHECK_SERVICE,
    API_PASSCHECK_SERVICE_PLAYERS,
)
from passcheck.models import PasscheckVerification, TeamRelationship
from passcheck.service.passcheck_service import (
    PasscheckService,
    PasscheckServicePlayers,
)

WORLD_DATE = datetime.date(2030, 5, 4)
BODY = {"roster": [], "official_name": "Ref", "note": ""}


@override_settings(DEBUG=True, DEBUG_DATE=WORLD_DATE)
class _KernelCase(TestCase):
    mode = ON

    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        w = cls.w
        cls.tm_x = w.user_with("tm-x", preset="TEAM_MANAGER", team=w.x).user
        cls.sk_x = w.user_with("sk-x", preset="SCOREKEEPER", team=w.x).user
        cls.tm_y = w.user_with("tm-y", preset="TEAM_MANAGER", team=w.y).user
        cls.la_a = w.user_with("la-a", preset="LEAGUE_ADMIN", league=w.a).user
        cls.la_b = w.user_with("la-b", preset="LEAGUE_ADMIN", league=w.b).user
        cls.nobody = User.objects.create_user("nobody")

    def setUp(self):
        shadow.flush()
        set_rollout(league="all", area="all", mode=self.mode)

    def client_for(self, user):
        client = APIClient()
        client.force_authenticate(user)
        pin_request_path_caches()
        return client

    def games(self, user, queries, gameday=None):
        kwargs = {} if gameday is None else {"gameday": gameday.pk}
        url = reverse(API_PASSCHECK_SERVICE, kwargs=kwargs)
        client = self.client_for(user)
        with self.assertNumQueries(queries):
            return client.get(url)

    def roster(self, user, team, gameday, queries, method="get"):
        url = reverse(
            API_PASSCHECK_SERVICE_PLAYERS,
            kwargs={"pk": team.pk, "gameday": gameday.pk},
        )
        client = self.client_for(user)
        with self.assertNumQueries(queries):
            if method == "put":
                return client.put(url, BODY, format="json")
            return client.get(url)


def ids(response):
    return sorted(game["id"] for game in response.data["games"])


class TestGamesList(_KernelCase):
    """The SPA's games list: the games the caller may run the pass check on."""

    def test_officiating_team_manager_gets_the_games_its_team_officiates(self):
        response = self.games(self.tm_x, 7)
        assert response.status_code == 200
        assert ids(response) == sorted([self.w.g1.pk, self.w.g_other.pk])

    def test_scorekeeper_gets_the_same_games(self):
        response = self.games(self.sk_x, 7)
        assert ids(response) == sorted([self.w.g1.pk, self.w.g_other.pk])

    def test_one_gameday_lists_only_the_games_the_team_officiates(self):
        # today the officiating account gets every game of the gameday
        response = self.games(self.tm_y, 7, gameday=self.w.gd)
        assert ids(response) == [self.w.g2.pk]

    def test_league_admin_without_a_team_sees_their_leagues_games(self):
        response = self.games(self.la_a, 7)
        assert ids(response) == sorted([self.w.g1.pk, self.w.g2.pk, self.w.g_other.pk])
        assert ids(self.games(self.la_b, 7)) == [self.w.g_b.pk]

    def test_without_a_grant_the_list_is_empty(self):
        response = self.games(self.nobody, 6)
        assert response.status_code == 200
        assert response.data["games"] == []

    def test_anonymous_is_refused(self):
        pin_request_path_caches()
        with self.assertNumQueries(0):
            response = APIClient().get(reverse(API_PASSCHECK_SERVICE))
        assert response.status_code == 401


class TestGamesListOff(_KernelCase):
    mode = OFF

    def test_a_personal_team_manager_gets_todays_refusal(self):
        response = self.games(self.tm_x, 5)
        assert response.status_code == 403

    # query-assertion-exempt: the request's count is asserted in games()
    def test_the_team_account_gets_todays_first_games(self):
        account = User.objects.create_user(self.w.x.name)
        response = self.games(account, 9)
        assert response.status_code == 200
        assert ids(response) == sorted([self.w.g1.pk, self.w.g_other.pk])


class TestRefereeGames(_KernelCase):
    """A signed-up referee (D30) gets the games list (service level: the
    official actor's authentication arrives with R3-4)."""

    def decide_for(self, actor):
        return lambda game, legacy: decide(actor, "passcheck.run", game, legacy=legacy)

    def test_signed_up_referee_gets_every_game_of_that_gameday(self):
        self.w.signup(self.w.gd)
        actor = Actor(official_id=self.w.official.pk)
        with self.assertNumQueries(8):
            data = PasscheckService().get_passcheck_games(
                team_id="", decide_game=self.decide_for(actor)
            )
        assert sorted(g["id"] for g in data["games"]) == sorted(
            [self.w.g1.pk, self.w.g2.pk]
        )

    def test_a_late_signup_gives_nothing(self):
        self.w.signup(self.w.gd, on_time=False)
        actor = Actor(official_id=self.w.official.pk)
        with self.assertNumQueries(7):
            data = PasscheckService().get_passcheck_games(
                team_id="", decide_game=self.decide_for(actor)
            )
        assert data["games"] == []

    def test_referee_verification_is_stored_as_official(self):
        with self.assertNumQueries(9):
            PasscheckServicePlayers().create_roster_and_passcheck_verification(
                self.w.y.pk, self.w.gd.pk, None, BODY, official_id=self.w.official.pk
            )
        row = PasscheckVerification.objects.get(team=self.w.y, gameday=self.w.gd)
        assert row.user_id is None and row.official_id == self.w.official.pk


class TestStatus(_KernelCase):
    """Completion counts per checked team, whoever submitted (D35)."""

    def status(self, user, queries):
        client = self.client_for(user)
        with self.assertNumQueries(queries):
            return client.get(reverse(API_PASSCHECK_GAMES_STATUS))

    def verify(self, team, gameday, user):
        PasscheckVerification.objects.create(
            team=team, gameday=gameday, user=user, official_name="R"
        )

    def test_incomplete_until_every_team_of_the_first_games_is_checked(self):
        self.verify(self.w.y, self.w.gd, self.la_a)
        assert self.status(self.tm_x, 6).data == {"completed": False}

    def test_complete_when_others_checked_the_teams(self):
        for gameday in (self.w.gd, self.w.other_gd):
            for team in (self.w.y, self.w.z):
                self.verify(team, gameday, self.la_a)
        assert self.status(self.tm_x, 6).data == {"completed": True}

    def test_no_games_is_not_complete(self):
        assert self.status(self.nobody, 4).data == {"completed": False}


class TestRosterRead(_KernelCase):
    def setUp(self):
        super().setUp()
        patcher = patch.object(
            PasscheckService,
            "get_roster_with_validation",
            autospec=True,
            side_effect=lambda service, team, gd: {
                "exempt": service.user_permission.is_staff
            },
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_officiating_team_manager_reads_the_opponents_roster(self):
        response = self.roster(self.tm_x, self.w.y, self.w.gd, 6)
        assert response.status_code == 200
        assert response.data == {"exempt": False}  # the date rule applies

    # query-assertion-exempt: the request's count is asserted in roster()
    def test_a_partner_teams_roster_through_the_playing_team(self):
        partner = type(self.w.x).objects.create(name="P", description="P", location="x")
        relation = TeamRelationship.objects.create(team=self.w.y, league=self.w.a)
        relation.additional_teams.add(partner)
        response = self.roster(self.tm_x, partner, self.w.gd, 6)
        assert response.status_code == 200

    def test_team_manager_reads_their_own_roster(self):
        # Y plays g_b, officiated by Z: only roster.read on Y lets its TM in
        response = self.roster(self.tm_y, self.w.y, self.w.gd_b, 6)
        assert response.status_code == 200

    def test_the_opponents_roster_only_through_the_pass_check(self):
        # X plays against Y on g_b but does not officiate it
        response = self.roster(self.tm_x, self.w.y, self.w.gd_b, 5)
        assert response.status_code == 403

    def test_league_admin_is_exempt_from_the_date_rule(self):
        response = self.roster(self.la_a, self.w.y, self.w.gd, 6)
        assert response.data == {"exempt": True}

    def test_another_leagues_admin_is_refused(self):
        response = self.roster(self.la_b, self.w.y, self.w.gd, 5)
        assert response.status_code == 403


class TestRosterWrite(_KernelCase):
    # query-assertion-exempt: the request's count is asserted in roster()
    def test_officiating_team_manager_writes_the_opponents_roster(self):
        response = self.roster(self.tm_x, self.w.y, self.w.gd, 14, method="put")
        assert response.status_code == 200
        row = PasscheckVerification.objects.get(team=self.w.y, gameday=self.w.gd)
        assert row.user_id == self.tm_x.pk and row.official_id is None

    def test_scorekeeper_writes_too(self):
        response = self.roster(self.sk_x, self.w.z, self.w.gd, 14, method="put")
        assert response.status_code == 200

    # query-assertion-exempt: the request's count is asserted in roster()
    def test_a_team_that_does_not_officiate_that_game_is_refused(self):
        response = self.roster(self.tm_x, self.w.y, self.w.gd_b, 5, method="put")
        assert response.status_code == 403
        assert not PasscheckVerification.objects.exists()


class TestTransferApproveKernel(TestCase):
    """``transfer.approve`` per side (D26): its team's TM or its league's LA."""

    @classmethod
    def setUpTestData(cls):
        cls.w = World()

    def test_each_side_by_its_team_manager_or_league_admin(self):
        w = self.w
        tm_x = w.user_with("tm-x", preset="TEAM_MANAGER", team=w.x)
        la_a = w.user_with("la-a", preset="LEAGUE_ADMIN", league=w.a)
        la_b = w.user_with("la-b", preset="LEAGUE_ADMIN", league=w.b)
        with self.assertNumQueries(8):
            assert can(tm_x, "transfer.approve", w.x)
            assert not can(tm_x, "transfer.approve", w.y)
            assert can(la_a, "transfer.approve", w.x)
            assert can(la_a, "transfer.approve", w.y)
            assert not can(la_a, "transfer.approve", w.z)
            assert can(la_b, "transfer.approve", w.z)
            assert not can(la_b, "transfer.approve", w.x)


class TestMixedRollout(_KernelCase):
    """League A on, league B off: both have games that day (review B1)."""

    mode = OFF

    def setUp(self):
        super().setUp()
        set_rollout(league=self.w.a, area="rosters", mode=ON)

    def test_games_list_shows_the_kernels_games_beside_todays_refusal(self):
        # B's game answers with today's rule, which refuses the personal TM
        response = self.games(self.tm_x, 8)
        assert response.status_code == 200
        assert ids(response) == sorted([self.w.g1.pk, self.w.g_other.pk])

    def test_status_counts_whoever_submitted_while_another_league_is_off(self):
        for gameday in (self.w.gd, self.w.other_gd):
            for team in (self.w.y, self.w.z):
                PasscheckVerification.objects.create(
                    team=team, gameday=gameday, user=self.la_a, official_name="R"
                )
        client = self.client_for(self.tm_x)
        with self.assertNumQueries(7):
            response = client.get(reverse(API_PASSCHECK_GAMES_STATUS))
        assert response.data == {"completed": True}


class TestRosterReadShadow(_KernelCase):
    """Shadow compares the action the kernel would use (review B2)."""

    mode = SHADOW

    def test_own_team_read_is_compared_as_roster_read(self):
        with self.assertNoLogs("authz.shadow", "WARNING"):
            response = self.roster(self.tm_y, self.w.y, self.w.gd_b, 10)
        assert response.status_code != 403  # 404: no eligibility rule in this world

    def test_opponents_roster_is_compared_as_passcheck_read(self):
        with self.assertLogs("authz.shadow", "WARNING") as logs:
            self.roster(self.tm_x, self.w.y, self.w.gd_b, 10)
        assert "action=passcheck.read" in logs.output[0]
        assert "kind=narrowing" in logs.output[0]

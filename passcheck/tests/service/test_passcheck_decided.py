"""The pass-check service with per-game decisions (R3-5), and today's rules.

``decide_game`` stubs stand in for the kernel: ``LEGACY`` answers every game
as today (area *off*), ``KERNEL(ids)`` allows exactly those games without
asking today's rule (area *on*). World: see ``access.tests.world``.
"""

import datetime

import pytest
from django.test import TestCase, override_settings
from rest_framework.exceptions import NotAuthenticated

from access.tests.world import World
from gamedays.models import Gameinfo, Gameresult, Team
from gamedays.service.placeholder_team import get_or_create_placeholder_team
from gamedays.service.team_permission import UserRequestPermission
from passcheck.api.authz import pick_game, related_team_ids, require_user
from passcheck.models import PasscheckVerification, TeamRelationship
from passcheck.service.passcheck_service import PasscheckException, PasscheckService
from core.authz import Actor

WORLD_DATE = datetime.date(2030, 5, 4)


def LEGACY(game, legacy):
    return legacy()


def KERNEL(ids):
    return lambda game, legacy: game.pk in ids


def game_ids(data):
    return sorted(game["id"] for game in data["games"])


@override_settings(DEBUG=True, DEBUG_DATE=WORLD_DATE)
class TestGames(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        Team.objects.create(name="Idle", description="Idle", location="x")

    def service(self, staff=False):
        return PasscheckService(UserRequestPermission(is_staff=staff))

    def test_today_staff_without_a_team_gets_every_game(self):
        with self.assertNumQueries(3):
            data = self.service(staff=True).get_passcheck_games("staff")
        w = self.w
        assert game_ids(data) == sorted([w.g1.pk, w.g2.pk, w.g_other.pk, w.g_b.pk])

    def test_today_one_gameday_lists_all_its_games_for_an_officiating_team(self):
        with self.assertNumQueries(4):
            data = self.service().get_passcheck_games("Y", gameday_id=self.w.gd.pk)
        assert game_ids(data) == sorted([self.w.g1.pk, self.w.g2.pk])

    def test_today_one_gameday_refuses_a_team_that_does_not_officiate(self):
        with self.assertNumQueries(2):
            with pytest.raises(PasscheckException):
                self.service().get_passcheck_games("Idle", gameday_id=self.w.gd.pk)

    def test_today_a_team_without_games_is_refused(self):
        with self.assertNumQueries(2):
            with pytest.raises(PasscheckException):
                self.service().get_passcheck_games("Idle")

    def test_off_answers_like_today(self):
        with self.assertNumQueries(7):
            data = self.service().get_passcheck_games("X", decide_game=LEGACY)
        assert game_ids(data) == sorted([self.w.g1.pk, self.w.g_other.pk])

    def test_off_keeps_todays_refusal(self):
        with self.assertNumQueries(3):
            with pytest.raises(PasscheckException):
                self.service().get_passcheck_games("Idle", decide_game=LEGACY)

    def test_off_runs_the_gate_before_todays_rule(self):
        def gate():
            raise NotAuthenticated()

        with self.assertNumQueries(1):
            with pytest.raises(NotAuthenticated):
                self.service().get_passcheck_games(
                    "", decide_game=LEGACY, legacy_gate=gate
                )

    def test_on_lists_the_allowed_games(self):
        with self.assertNumQueries(3):
            data = self.service().get_passcheck_games(
                "", decide_game=KERNEL({self.w.g2.pk})
            )
        assert game_ids(data) == [self.w.g2.pk]

    def test_a_placeholder_side_is_listed_but_not_checkable(self):
        winner, _ = get_or_create_placeholder_team("Gewinner HF1")
        Gameresult.objects.filter(gameinfo=self.w.g2, isHome=False).update(team=winner)
        with self.assertNumQueries(3):
            data = self.service().get_passcheck_games(
                "", decide_game=KERNEL({self.w.g2.pk})
            )
        [game] = data["games"]
        assert game["home"]["isCheckable"] is True
        assert game["away"]["name"] == "Gewinner HF1"
        assert game["away"]["isCheckable"] is False

    def test_mixed_modes_combine_kernel_and_todays_answers(self):
        w = self.w

        def mixed(game, legacy):
            return game.pk == w.g2.pk or legacy()

        with self.assertNumQueries(7):
            data = self.service().get_passcheck_games("X", decide_game=mixed)
        assert game_ids(data) == sorted([w.g1.pk, w.g2.pk, w.g_other.pk])

    @override_settings(DEBUG_DATE=datetime.date(2031, 1, 1))
    def test_a_day_without_games_answers_like_today(self):
        with self.assertNumQueries(3):
            with pytest.raises(PasscheckException):
                self.service().get_passcheck_games("X", decide_game=KERNEL(set()))

    @override_settings(DEBUG=False)
    def test_without_debug_today_is_the_real_date(self):
        with self.assertNumQueries(5):
            data = self.service(staff=True).get_passcheck_games(
                "staff", decide_game=LEGACY
            )
        assert data["games"] == []


@override_settings(DEBUG=True, DEBUG_DATE=WORLD_DATE)
class TestStatus(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        from django.contrib.auth.models import User

        cls.x_account = User.objects.create_user("X")
        Team.objects.create(name="Idle", description="Idle", location="x")

    def status(self, team, decide_game=None, queries=0):
        with self.assertNumQueries(queries):
            return PasscheckService().get_passcheck_status(team, decide_game)

    # query-assertion-exempt: the call's count is asserted in status()
    def test_today_a_team_without_an_account_team_is_not_complete(self):
        assert self.status("nobody", queries=1) == {"completed": False}

    # query-assertion-exempt: the call's count is asserted in status()
    def test_today_a_team_without_games_is_not_complete(self):
        assert self.status("Idle", queries=2) == {"completed": False}

    # query-assertion-exempt: the call's count is asserted in status()
    def test_today_counts_the_teams_own_verifications(self):
        w = self.w
        for gameday in (w.gd, w.other_gd):
            for team in (w.y, w.z):
                PasscheckVerification.objects.create(
                    team=team, gameday=gameday, user=self.x_account, official_name="R"
                )
        assert self.status("X", queries=5) == {"completed": True}
        assert self.status("X", LEGACY, queries=9) == {"completed": True}

    # query-assertion-exempt: the call's count is asserted in status()
    def test_on_counts_every_checked_team_whoever_submitted(self):
        w = self.w
        PasscheckVerification.objects.create(
            team=w.x, gameday=w.gd, user=None, official=w.official, official_name="R"
        )
        PasscheckVerification.objects.create(
            team=w.z, gameday=w.gd, user=self.x_account, official_name="R"
        )
        assert self.status("", KERNEL({w.g2.pk}), queries=3) == {"completed": True}

    # query-assertion-exempt: the call's count is asserted in status()
    def test_on_with_a_game_without_teams_is_not_complete(self):
        game = Gameinfo.objects.create(
            gameday=self.w.gd, scheduled=datetime.time(9), field=2, officials=self.w.x
        )
        assert self.status("", KERNEL({game.pk}), queries=2) == {"completed": False}

    def _early_game(self, home, away):
        """A game before all others whose sides are ``home`` and ``away``."""
        game = Gameinfo.objects.create(
            gameday=self.w.gd, scheduled=datetime.time(8), field=2, officials=self.w.x
        )
        for team in (home, away):
            Gameresult.objects.create(gameinfo=game, team=team, isHome=team is home)
        return game

    # query-assertion-exempt: the call's count is asserted in status()
    def test_a_placeholder_side_is_not_waited_for(self):
        winner, _ = get_or_create_placeholder_team("Gewinner HF1")
        game = self._early_game(self.w.y, winner)
        assert self.status("", KERNEL({game.pk}), queries=3) == {"completed": False}
        assert self.status("X", queries=5) == {"completed": False}
        PasscheckVerification.objects.create(
            team=self.w.y, gameday=self.w.gd, user=self.x_account, official_name="R"
        )
        assert self.status("", KERNEL({game.pk}), queries=3) == {"completed": True}
        assert self.status("X", queries=5) == {"completed": True}

    # query-assertion-exempt: the call's count is asserted in status()
    def test_a_game_of_two_placeholders_is_not_complete(self):
        winner, _ = get_or_create_placeholder_team("Gewinner HF1")
        loser, _ = get_or_create_placeholder_team("Verlierer HF1")
        game = self._early_game(winner, loser)
        assert self.status("", KERNEL({game.pk}), queries=2) == {"completed": False}
        assert self.status("X", queries=4) == {"completed": False}

    # query-assertion-exempt: the call's count is asserted in status()
    def test_on_without_an_allowed_game_is_not_complete(self):
        assert self.status("", KERNEL(set()), queries=1) == {"completed": False}

    @override_settings(DEBUG_DATE=datetime.date(2031, 1, 1))
    # query-assertion-exempt: the call's count is asserted in status()
    def test_a_day_without_games_answers_like_today(self):
        assert self.status("X", KERNEL(set()), queries=3) == {"completed": False}

    def test_todays_status_games_for_unknown_and_idle_teams(self):
        service = PasscheckService()
        with self.assertNumQueries(4):
            assert list(service._legacy_status_games("nobody")) == []
            assert list(service._legacy_status_games("Idle")) == []

    @override_settings(DEBUG=False)
    # query-assertion-exempt: the call's count is asserted in status()
    def test_without_debug_today_is_the_real_date(self):
        assert PasscheckService._today().date() == datetime.date.today()
        assert self.status("Idle", queries=2) == {"completed": False}


class TestDecisionObject(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()

    def test_related_teams_in_both_directions(self):
        w = self.w
        partner = Team.objects.create(name="P", description="P", location="x")
        TeamRelationship.objects.create(team=w.z, league=w.b)  # no partners
        relation = TeamRelationship.objects.create(team=w.y, league=w.a)
        relation.additional_teams.add(partner)
        with self.assertNumQueries(3):
            assert related_team_ids(partner.pk) == {partner.pk, w.y.pk}
            assert related_team_ids(w.y.pk) == {partner.pk, w.y.pk}
            assert related_team_ids(w.z.pk) == {w.z.pk}

    def test_a_team_without_a_game_is_decided_on_the_team(self):
        partner = Team.objects.create(name="P", description="P", location="x")
        with self.assertNumQueries(3):
            assert pick_game(Actor(), "passcheck.read", partner.pk, self.w.gd.pk) == (
                partner
            )

    def test_require_user_refuses_without_a_django_user(self):
        class Request:
            user = None

        with self.assertNumQueries(0):
            with pytest.raises(NotAuthenticated):
                require_user(Request())

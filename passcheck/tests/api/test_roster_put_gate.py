"""R0-5 (D28): interim gate on ``PUT`` of a gameday roster."""

from datetime import timedelta

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    GameresultFactory,
    TeamFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from passcheck.api.urls import API_PASSCHECK_SERVICE_PLAYERS
from passcheck.models import PasscheckVerification
from passcheck.tests.setup_factories.factories_passcheck import EligibilityRuleFactory
from roster.models import PlayerBan, PlayerlistGameday
from roster.tests.setup_factories.factories_roster import PlayerlistFactory


class TestRosterPutGate(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author = User.objects.create_user(username="gameday-author")
        cls.staff = User.objects.create_user(username="staff", is_staff=True)
        cls.home = TeamFactory(name="HomeTeam")
        cls.away = TeamFactory(name="AwayTeam")
        cls.officials = TeamFactory(name="OfficialsTeam")
        cls.outsider = TeamFactory(name="OutsiderTeam")
        cls.gameday = GamedayFactory(author=cls.author)
        game = GameinfoFactory(gameday=cls.gameday, officials=cls.officials)
        GameresultFactory(gameinfo=game, team=cls.home, isHome=True)
        GameresultFactory(gameinfo=game, team=cls.away, isHome=False)
        cls.users = {
            team.name: User.objects.create_user(username=team.name)
            for team in (cls.home, cls.away, cls.officials, cls.outsider)
        }

    def setUp(self):
        cache.clear()

    def put(self, user, team=None, gameday=None):
        client = APIClient()
        if user is not None:
            client.force_authenticate(user=user)
        team = team or self.home
        gameday = gameday or self.gameday
        url = reverse(
            API_PASSCHECK_SERVICE_PLAYERS,
            kwargs={"pk": team.pk, "gameday": gameday.pk},
        )
        return client.put(
            url, {"roster": [], "official_name": "Ref", "note": ""}, format="json"
        )

    def test_anonymous_is_refused_and_nothing_is_written(self):
        with self.assertNumQueries(2):
            assert self.put(None).status_code in (401, 403)
        assert PasscheckVerification.objects.count() == 0

    def test_a_team_that_is_not_on_the_gameday_gets_403_and_the_db_is_unchanged(self):
        with self.assertNumQueries(5):
            response = self.put(self.users["OutsiderTeam"])
        assert response.status_code == 403
        assert PasscheckVerification.objects.count() == 0

    def test_a_playing_team_may_write(self):
        with self.assertNumQueries(14):
            response = self.put(self.users["HomeTeam"])
        assert response.status_code == 200
        assert PasscheckVerification.objects.count() == 1

    def test_the_officiating_team_may_write_the_opponents_roster(self):
        with self.assertNumQueries(14):
            response = self.put(self.users["OfficialsTeam"], team=self.away)
        assert response.status_code == 200
        assert PasscheckVerification.objects.filter(team=self.away).count() == 1

    def test_the_gameday_author_may_write(self):
        with self.assertNumQueries(13):
            response = self.put(self.author)
        assert response.status_code == 200

    def test_staff_may_write(self):
        with self.assertNumQueries(13):
            response = self.put(self.staff)
        assert response.status_code == 200

    def put_selection(self, user, selections):
        client = APIClient()
        client.force_authenticate(user=user)
        url = reverse(
            API_PASSCHECK_SERVICE_PLAYERS,
            kwargs={"pk": self.home.pk, "gameday": self.gameday.pk},
        )
        return client.put(
            url,
            {"roster": selections, "official_name": "Ref", "note": ""},
            format="json",
        )

    def test_a_banned_player_cannot_be_submitted(self):
        row = PlayerlistFactory(team=self.home)
        PlayerBan.objects.create(
            player=row.player,
            ban_type="disciplinary",
            start_date=self.gameday.date - timedelta(days=1),
            end_date=self.gameday.date + timedelta(days=1),
            rule_reference="§147",
        )
        with self.assertNumQueries(10):
            response = self.put_selection(
                self.users["HomeTeam"], [{"id": row.pk, "jersey_number": 5}]
            )
        assert response.status_code == 400
        assert "§147" in str(response.data)
        assert PasscheckVerification.objects.count() == 0
        assert not PlayerlistGameday.objects.filter(gameday=self.gameday).exists()

    def test_a_malformed_payload_is_400_and_writes_nothing(self):
        client = APIClient()
        client.force_authenticate(user=self.staff)
        url = reverse(
            API_PASSCHECK_SERVICE_PLAYERS,
            kwargs={"pk": self.home.pk, "gameday": self.gameday.pk},
        )
        pin_request_path_caches()
        for payload in ({}, [], {"roster": "x"}, {"roster": ["x"]}, {"roster": [{}]}):
            with self.subTest(payload), self.assertNumQueries(2):
                response = client.put(url, payload, format="json")
            assert response.status_code == 400
        assert PasscheckVerification.objects.count() == 0

    def test_an_unknown_team_is_404(self):
        class Missing:
            pk = 999999

        with self.assertNumQueries(5):
            response = self.put(self.staff, team=Missing)
        assert response.status_code == 404
        client = APIClient()
        client.force_authenticate(user=self.staff)
        EligibilityRuleFactory(
            league=self.gameday.league,
            eligible_in=[self.gameday.league],
            max_gamedays=0,
            minimum_player_strength=0,
            is_relegation_allowed=True,
        )
        url = reverse(
            API_PASSCHECK_SERVICE_PLAYERS,
            kwargs={"pk": Missing.pk, "gameday": self.gameday.pk},
        )
        with self.assertNumQueries(9):
            assert client.get(url).status_code == 404

    def test_an_unknown_gameday_is_404(self):
        class Missing:
            pk = 999999

        with self.assertNumQueries(3):
            response = self.put(self.staff, gameday=Missing)
        assert response.status_code == 404

    def test_a_team_playing_on_another_gameday_gets_403(self):
        other_day = GamedayFactory(author=self.author)
        game = GameinfoFactory(gameday=other_day, officials=self.officials)
        GameresultFactory(gameinfo=game, team=self.outsider, isHome=True)
        with self.assertNumQueries(5):
            response = self.put(self.users["OutsiderTeam"])
        assert response.status_code == 403
        assert PasscheckVerification.objects.count() == 0

    # query-assertion-exempt: patched refusal raises before any write; pins the leak guard, not query shape.
    def test_the_ban_detail_is_rebuilt_and_never_forwards_the_exception_text(self):
        from unittest.mock import patch

        from core.roster_port import BannedPlayerSelected

        row = PlayerlistFactory(team=self.home)
        with patch(
            "roster.service.roster_service.RosterService._refuse_banned",
            side_effect=BannedPlayerSelected(
                "internal detail that must not leak",
                entries=[("Alice", "Gesperrt bis 2027-01-01 (§147).")],
            ),
        ):
            response = self.put_selection(
                self.users["HomeTeam"], [{"id": row.pk, "jersey_number": 5}]
            )

        assert response.status_code == 400
        body = str(response.data)
        assert "§147" in body
        assert "internal detail" not in body

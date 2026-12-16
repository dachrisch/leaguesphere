"""Phase 6: the sideline presence inherits the R0-5 PUT gate.

The passcheck PUT is the only writer: it already decides ``passcheck.run`` on
the game and falls back to ``_may_write_roster`` while that area is off. The
sideline payload rides in the same request, so an outsider gets the same 403
and no ``SidelinePresence`` row, and a banned sideline is refused like a banned
player.
"""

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
from passcheck.api.urls import API_PASSCHECK_SERVICE_PLAYERS
from passcheck.models import PasscheckVerification
from roster.models import PlayerBan, SidelinePresence, SidelineRole
from roster.tests.setup_factories.db_setup_roster import create_sideline_roles
from roster.tests.setup_factories.factories_roster import PlayerlistFactory


class SidelinePutFixture(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author = User.objects.create_user(username="sideline-gameday-author")
        cls.staff = User.objects.create_user(username="sideline-staff", is_staff=True)
        cls.home = TeamFactory(name="SideHomeTeam")
        cls.away = TeamFactory(name="SideAwayTeam")
        cls.officials = TeamFactory(name="SideOfficialsTeam")
        cls.outsider = TeamFactory(name="SideOutsiderTeam")
        cls.gameday = GamedayFactory(author=cls.author)
        game = GameinfoFactory(gameday=cls.gameday, officials=cls.officials)
        GameresultFactory(gameinfo=game, team=cls.home, isHome=True)
        GameresultFactory(gameinfo=game, team=cls.away, isHome=False)
        cls.users = {
            team.name: User.objects.create_user(username=team.name)
            for team in (cls.home, cls.away, cls.officials, cls.outsider)
        }
        create_sideline_roles()
        cls.physio = SidelineRole.objects.get(name="Physio")
        cls.sideline_row = PlayerlistFactory(
            team=cls.home, jersey_number=None, sideline_role=cls.physio
        )

    def setUp(self):
        cache.clear()

    def put(self, user, sideline=None, team=None):
        client = APIClient()
        if user is not None:
            client.force_authenticate(user=user)
        url = reverse(
            API_PASSCHECK_SERVICE_PLAYERS,
            kwargs={"pk": (team or self.home).pk, "gameday": self.gameday.pk},
        )
        payload = {"roster": [], "official_name": "Ref", "note": ""}
        if sideline is not None:
            payload["sideline"] = sideline
        return client.put(url, payload, format="json")

    def presence(self):
        return {
            row.playerlist_id: row.present
            for row in SidelinePresence.objects.filter(gameday=self.gameday)
        }


class TestSidelinePutGate(SidelinePutFixture):
    def test_a_team_that_is_not_on_the_gameday_gets_403_and_nothing_is_written(self):
        with self.assertNumQueries(5):
            response = self.put(
                self.users["SideOutsiderTeam"],
                sideline=[{"id": self.sideline_row.pk, "present": True}],
            )
        assert response.status_code == 403
        assert self.presence() == {}
        assert PasscheckVerification.objects.count() == 0

    def test_the_playing_team_saves_the_presence(self):
        with self.assertNumQueries(22):
            response = self.put(
                self.users["SideHomeTeam"],
                sideline=[{"id": self.sideline_row.pk, "present": True}],
            )
        assert response.status_code == 200
        assert self.presence() == {self.sideline_row.pk: True}

    def test_a_second_put_replaces_the_presence(self):
        self.put(
            self.users["SideHomeTeam"],
            sideline=[{"id": self.sideline_row.pk, "present": True}],
        )
        with self.assertNumQueries(15):
            response = self.put(
                self.users["SideHomeTeam"],
                sideline=[{"id": self.sideline_row.pk, "present": False}],
            )
        assert response.status_code == 200
        assert self.presence() == {self.sideline_row.pk: False}

    def test_a_banned_sideline_cannot_be_ticked(self):
        PlayerBan.objects.create(
            player=self.sideline_row.player,
            ban_type="disciplinary",
            start_date=self.gameday.date - timedelta(days=1),
            end_date=self.gameday.date + timedelta(days=1),
            rule_reference="§147",
        )
        with self.assertNumQueries(15):
            response = self.put(
                self.users["SideHomeTeam"],
                sideline=[{"id": self.sideline_row.pk, "present": True}],
            )
        assert response.status_code == 400
        assert "§147" in str(response.data)
        assert self.presence() == {}
        assert PasscheckVerification.objects.count() == 0

    def test_a_banned_sideline_can_be_unticked(self):
        PlayerBan.objects.create(
            player=self.sideline_row.player,
            ban_type="disciplinary",
            start_date=self.gameday.date - timedelta(days=1),
            end_date=self.gameday.date + timedelta(days=1),
            rule_reference="§147",
        )
        with self.assertNumQueries(19):
            response = self.put(
                self.users["SideHomeTeam"],
                sideline=[{"id": self.sideline_row.pk, "present": False}],
            )
        assert response.status_code == 200
        assert self.presence() == {self.sideline_row.pk: False}

    def test_a_payload_without_sideline_leaves_the_presence_alone(self):
        SidelinePresence.objects.create(
            playerlist=self.sideline_row, gameday=self.gameday, present=True
        )
        with self.assertNumQueries(14):
            response = self.put(self.users["SideHomeTeam"])
        assert response.status_code == 200
        assert self.presence() == {self.sideline_row.pk: True}

    def test_a_main_team_put_does_not_clear_an_additional_teams_presence(self):
        # (a) the UI only sends the main team's sideline: the replacement must
        # not silently wipe the presence of the related teams.
        from passcheck.models import TeamRelationship

        additional = TeamFactory(name="SideAdditionalTeam")
        relationship = TeamRelationship.objects.create(
            team=self.home, league=self.gameday.league
        )
        relationship.additional_teams.add(additional)
        other_row = PlayerlistFactory(
            team=additional, jersey_number=None, sideline_role=self.physio
        )
        SidelinePresence.objects.create(
            playerlist=other_row, gameday=self.gameday, present=True
        )
        with self.assertNumQueries(19):
            response = self.put(
                self.users["SideHomeTeam"],
                sideline=[{"id": self.sideline_row.pk, "present": False}],
            )
        assert response.status_code == 200
        assert SidelinePresence.objects.get(playerlist=other_row).present is True

"""Verification reads the roster through the port; the API serves the same rows.

Phase R2's contract in one test: passcheck's verification endpoint, roster's REST
endpoint and the in-process port all answer with the same players. If they ever
drift, the alpha comparison in R3 would be comparing two different rosters.
"""

from http import HTTPStatus

import pytest
from django.test import TestCase
from rest_framework.test import APIClient

from core import roster_port
from gamedays.models import Gameday
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import (
    GameinfoFactory,
    GameresultFactory,
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
)
from passcheck.models import Player as FrozenPlayer
from passcheck.models import Playerlist as FrozenPlayerlist
from passcheck.models import PlayerlistGameday as FrozenPlayerlistGameday
from passcheck.service.passcheck_service import PasscheckService
from passcheck.tests.setup_factories.factories_passcheck import EligibilityRuleFactory
from roster.management.commands.roster_parity_check import frozen_read
from roster.models import Playerlist
from roster.tests.setup_factories.db_setup_roster import DbSetupRoster


class TestRosterPortParity(TestCase):
    def setUp(self):
        self.league = LeagueFactory(name="Parity League")
        self.season = SeasonFactory(name="Parity Season")
        self.team = TeamFactory(name="ParityTeam", description="ParityTeam")
        SeasonLeagueTeamFactory(
            season=self.season, league=self.league, teams=[self.team]
        )
        self.gameday: Gameday = DBSetup().create_empty_gameday()
        self.gameday.league = self.league
        self.gameday.season = self.season
        self.gameday.save(update_fields=["league", "season"])
        home = TeamFactory(name="ParityHome", description="ParityHome")
        game = GameinfoFactory(gameday=self.gameday, officials=self.team)
        GameresultFactory(gameinfo=game, team=home, isHome=True)
        EligibilityRuleFactory(
            league=self.league,
            eligible_in=[self.league],
            max_gamedays=99,
            minimum_player_strength=0,
        )
        _, self.female, self.young, _ = DbSetupRoster.create_playerlist_for_team(
            self.team, [self.gameday]
        )
        self.staff = DBSetup().create_new_user("parity-staff", is_staff=True)

    def _roster_ids_from_port(self):
        return [
            row["id"]
            for row in roster_port.roster_for_gameday(self.team.pk, self.gameday.pk)
        ]

    def _roster_ids_from_api(self):
        return [row["id"] for row in self._api_rows()]

    def _api_rows(self):
        client = APIClient()
        client.force_authenticate(user=self.staff)
        response = client.get(
            f"/api/roster/team/{self.team.pk}/gameday/{self.gameday.pk}/"
        )
        assert response.status_code == HTTPStatus.OK
        return response.json()

    def test_the_port_and_the_api_answer_the_same_players(self):
        with self.assertNumQueries(2):
            port_ids = self._roster_ids_from_port()
        api_ids = self._roster_ids_from_api()
        assert port_ids
        assert port_ids == api_ids
        assert set(port_ids) == set(
            Playerlist.objects.filter(team=self.team).values_list("id", flat=True)
        )

    @pytest.mark.query_assertion_exempt("the API render's nav league list is cached")
    def test_the_api_row_is_the_ports_row(self):
        """Not just the same ids: every field a client reads is the port's."""
        rows = roster_port.roster_for_gameday(self.team.pk, self.gameday.pk)
        served = {row["id"]: row for row in self._api_rows()}
        assert len(served) == len(rows)
        for row in rows:
            assert served[row["id"]] == {
                "id": row["id"],
                "first_name": row["player__person__first_name"],
                "last_name": row["player__person__last_name"],
                "pass_number": row["player__pass_number"],
                "sex": row["player__person__sex"],
                "year_of_birth": row["player__person__year_of_birth"],
                "jersey_number": (
                    row["gameday_jersey"]
                    if row["gameday_jersey"] is not None
                    else row["jersey_number"]
                ),
                "gameday_jersey": row["gameday_jersey"],
                "is_selected": bool(row["is_selected"]),
                "joined_on": row["joined_on"].isoformat(),
                "left_on": (
                    row["left_on"].isoformat() if row["left_on"] is not None else None
                ),
                "left_reason": row["left_reason"],
            }

    # query-assertion-exempt: the API render's nav league list is cached per process
    def test_passcheck_verification_serves_the_roster_through_the_port(self):
        client = APIClient()
        client.force_authenticate(user=self.staff)
        response = client.get(
            f"/api/passcheck/roster/{self.team.pk}/gameday/{self.gameday.pk}"
        )
        assert response.status_code == HTTPStatus.OK
        payload = response.json()
        verified_ids = {row["id"] for row in payload["team"]["roster"]}
        assert verified_ids == set(self._roster_ids_from_api())

    @pytest.mark.query_assertion_exempt("asserts the registration, no query")
    def test_the_port_is_registered_by_the_roster_app(self):
        assert roster_port.reader_registered() is True

    def test_the_parity_harness_reads_what_the_verification_fallback_reads(self):
        """The harness's frozen read must be the read the alpha rollback serves.

        `roster_parity_check` cannot import passcheck, so it re-expresses the
        pre-R2 read over passcheck's models by name. If the two ever disagree,
        the harness would certify a read nobody serves.
        """
        frozen = FrozenPlayer.objects.create(
            person=self.female.player.person, pass_number="1"
        )
        entry = FrozenPlayerlist.objects.create(
            team=self.team, player=frozen, jersey_number=9
        )
        FrozenPlayerlistGameday.objects.create(
            playerlist=entry, gameday=self.gameday, gameday_jersey=19
        )
        with self.assertNumQueries(4):
            harness = frozen_read(
                FrozenPlayerlist, FrozenPlayerlistGameday, self.team.pk, self.gameday
            )
            fallback = {
                row["id"]: row
                for row in PasscheckService()._frozen_roster(
                    self.team.pk, self.gameday.pk
                )
            }
        assert set(harness) == set(fallback) == {entry.pk}
        assert harness[entry.pk] == {
            "jersey_number": fallback[entry.pk]["jersey_number"],
            "gameday_jersey": fallback[entry.pk]["gameday_jersey"],
            "is_selected": bool(fallback[entry.pk]["is_selected"]),
        }

"""Wechselschluss §60b: the transfer deadline and its hardship override (Phase 8).

The deadline is a season-level date on ``LeagueSeasonConfig``. After it, a
transfer can only be completed with a hardship reason; the service refuses it
otherwise and the league decision form asks for that reason.
"""

from datetime import date, timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from gamedays.models import SeasonLeagueTeam
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import (
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from league_table.tests.setup_factories.factories_leaguetable import (
    LeagueSeasonConfigFactory,
)
from roster.constants import ROSTER_PLAYER_TRANSFER
from roster.models import PlayerlistTransfer
from roster.service.transfer_deadline_service import TransferDeadlineService
from roster.service.transfer_service import TransferDeadlinePassed, TransferService
from roster.tests.setup_factories.ban_setup import create_ban_scenario
from roster.tests.setup_factories.factories_roster import PlayerlistFactory

TODAY = timezone.localdate()


class DeadlineFixture(TestCase):
    def setUp(self):
        self.staff = DBSetup().create_new_user("deadline-staff", is_staff=True)

    def scenario(self, deadline=None):
        config = {"transfer_deadline": deadline} if deadline is not None else None
        return create_ban_scenario(
            config=config, season_started=False, season_name="2030"
        )

    def approve(self, scenario, **kwargs):
        return TransferService(
            scenario.roster_row, scenario.receiving_team, user=self.staff
        ).league_approve(**kwargs)


class TestDeadlineLookup(DeadlineFixture):
    def test_the_deadline_comes_from_the_receiving_teams_league_config(self):
        scenario = self.scenario(date(2030, 1, 15))
        with self.assertNumQueries(2):
            assert TransferDeadlineService(scenario.transfer).deadline() == date(
                2030, 1, 15
            )

    def test_without_a_config_there_is_no_deadline(self):
        scenario = self.scenario()
        with self.assertNumQueries(2):
            assert TransferDeadlineService(scenario.transfer).deadline() is None
        with self.assertNumQueries(2):
            assert TransferDeadlineService(scenario.transfer).verdict().reason == ""

    def test_a_transfer_without_a_season_has_no_deadline(self):
        scenario = self.scenario()
        scenario.transfer.season = None
        scenario.transfer.save(update_fields=["season"])
        scenario.roster_row.season = None
        scenario.roster_row.save(update_fields=["season"])
        with self.assertNumQueries(1):
            assert TransferDeadlineService(scenario.transfer).deadline() is None

    def test_a_team_without_a_season_league_row_uses_its_current_league(self):
        scenario = self.scenario()
        SeasonLeagueTeam.objects.get(
            season=scenario.season, league=scenario.league
        ).teams.remove(scenario.receiving_team)
        other = SeasonFactory(name="2031")
        SeasonLeagueTeamFactory(
            season=other, league=scenario.league, teams=[scenario.receiving_team]
        )
        LeagueSeasonConfigFactory(
            league=scenario.league,
            season=scenario.season,
            transfer_deadline=date(2030, 1, 15),
        )
        with self.assertNumQueries(3):
            assert TransferDeadlineService(scenario.transfer).deadline() == date(
                2030, 1, 15
            )

    def test_without_a_configured_date_there_is_no_deadline(self):
        scenario = self.scenario()
        LeagueSeasonConfigFactory(
            league=scenario.league, season=scenario.season, transfer_deadline=None
        )
        with self.assertNumQueries(2):
            assert TransferDeadlineService(scenario.transfer).deadline() is None


class TestDeadlineBlocks(DeadlineFixture):
    def test_a_transfer_after_the_deadline_is_blocked(self):
        scenario = self.scenario(TODAY - timedelta(days=1))
        with self.assertNumQueries(6):
            with self.assertRaises(TransferDeadlinePassed) as raised:
                self.approve(scenario)
        assert "Wechselschluss" in str(raised.exception)
        transfer = PlayerlistTransfer.objects.get(pk=scenario.transfer.pk)
        assert transfer.status == "pending"
        assert transfer.hardship_note == ""

    def test_a_hardship_note_allows_the_transfer_after_the_deadline(self):
        scenario = self.scenario(TODAY - timedelta(days=1))
        with self.assertNumQueries(27):
            transfer = self.approve(scenario, note="Antrag", hardship_note="Umzug")
        assert transfer.status == "approved"
        assert transfer.hardship_note == "Umzug"

    def test_before_the_deadline_no_hardship_is_needed(self):
        scenario = self.scenario(TODAY + timedelta(days=1))
        with self.assertNumQueries(27):
            transfer = self.approve(scenario)
        assert transfer.status == "approved"

    def test_the_deadline_day_itself_is_not_past(self):
        scenario = self.scenario(TODAY)
        with self.assertNumQueries(27):
            transfer = self.approve(scenario)
        assert transfer.status == "approved"


class DeadlineViewFixture(TestCase):
    def setUp(self):
        pin_request_path_caches()
        self.league = LeagueFactory(name="Deadline League")
        self.season = SeasonFactory(name="2026")
        self.giving = TeamFactory(name="Deadline Giving", description="Deadline Giving")
        self.receiving = TeamFactory(
            name="Deadline Receiving", description="Deadline Receiving"
        )
        SeasonLeagueTeamFactory(
            season=self.season, league=self.league, teams=[self.receiving]
        )
        self.config = LeagueSeasonConfigFactory(
            league=self.league,
            season=self.season,
            transfer_deadline=TODAY - timedelta(days=1),
        )
        self.entry = PlayerlistFactory(
            team=self.giving,
            season=self.season,
            player__person__year_of_birth=1990,
        )
        self.staff = DBSetup().create_new_user("deadline-view-staff", is_staff=True)
        self.url = reverse(ROSTER_PLAYER_TRANSFER, kwargs={"pk": self.entry.pk})
        TransferService(self.entry, self.receiving, user=self.staff).initiate(
            confirmed=True
        )
        self.client.force_login(self.staff)
        pin_request_path_caches()


class TestDeadlineInTheTransferView(DeadlineViewFixture):
    def test_the_form_requires_a_hardship_note_after_the_deadline(self):
        with self.assertNumQueries(43):
            response = self.client.post(self.url, {"action_type": "league_approve"})
        assert response.status_code == 200
        assert "hardship_note" in response.context["form"].errors
        assert PlayerlistTransfer.objects.get().status == "pending"

    def test_the_hardship_note_is_passed_to_the_approval(self):
        with self.assertNumQueries(51):
            response = self.client.post(
                self.url,
                {"action_type": "league_approve", "hardship_note": "Umzug"},
            )
        assert response.status_code == 302
        transfer = PlayerlistTransfer.objects.get()
        assert transfer.status == "approved"
        assert transfer.hardship_note == "Umzug"

    def test_the_field_is_shown_after_the_deadline(self):
        with self.assertNumQueries(32):
            response = self.client.get(self.url)
        assert "hardship_note" in response.context["form"].fields
        assert "Wechselschluss" in response.content.decode()

    def test_the_field_is_hidden_before_the_deadline(self):
        self.config.transfer_deadline = TODAY + timedelta(days=1)
        self.config.save(update_fields=["transfer_deadline"])
        with self.assertNumQueries(32):
            response = self.client.get(self.url)
        assert "hardship_note" not in response.context["form"].fields

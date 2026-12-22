"""Spielgemeinschaft (SG) loan wiring in passcheck (#3243)."""

from datetime import date

import pytest
from django.contrib.auth.models import User
from django.test import TestCase

from gamedays.models import SeasonLeagueTeam
from gamedays.service.team_permission import UserRequestPermission
from gamedays.tests.setup_factories.factories import (
    ClubFactory,
    GamedayFactory,
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
)
from passcheck.admin import TeamRelationshipAdminForm
from passcheck.models import (
    PasscheckVerification,
    TeamRelationship,
    partners_outside_club,
)
from passcheck.service.passcheck_service import (
    PasscheckService,
    PasscheckServicePlayers,
)
from passcheck.tests.setup_factories.factories_passcheck import EligibilityRuleFactory
from roster.models import PlayerBan, PlayerlistGameday, PlayerlistTransfer
from roster.tests.setup_factories.factories_roster import PlayerlistFactory


class TestSGPartners(TestCase):
    def setUp(self):
        self.club_a = ClubFactory(name="Partners A")
        self.club_b = ClubFactory(name="Partners B")
        self.club_c = ClubFactory(name="Partners C")
        self.sg = TeamFactory(name="Partners SG", description="Partners SG", is_sg=True)
        self.sg.sg_clubs.add(self.club_a, self.club_b)
        self.member_team = TeamFactory(
            name="Partners Member", description="Partners Member", club=self.club_a
        )
        self.outside_team = TeamFactory(
            name="Partners Outside", description="Partners Outside", club=self.club_c
        )
        self.unassigned_team = TeamFactory(
            name="Partners Unassigned", description="Partners Unassigned"
        )

    def test_sg_partners_are_teams_of_member_clubs_only(self):
        with self.assertNumQueries(1):
            assert partners_outside_club(
                self.sg, [self.member_team.pk, self.outside_team.pk]
            ) == [self.outside_team.pk]
        with self.assertNumQueries(1):
            assert partners_outside_club(self.sg, [self.unassigned_team.pk]) == [
                self.unassigned_team.pk
            ]

    # query-assertion-exempt: admin form validation outcome; partners_outside_club query cost is asserted separately
    def test_admin_form_accepts_an_sg_member_club_partner_and_lower_team(self):
        league = LeagueFactory(name="SG Admin Form League")
        relationship = TeamRelationship.objects.create(team=self.sg, league=league)
        form = TeamRelationshipAdminForm(
            data={
                "team": self.sg.pk,
                "league": league.pk,
                "additional_teams": [self.member_team.pk],
                "lower_teams": [self.member_team.pk],
            },
            instance=relationship,
        )
        assert form.is_valid(), form.errors

    # query-assertion-exempt: admin form validation outcome; partners_outside_club query cost is asserted separately
    def test_admin_form_refuses_an_sg_partner_outside_the_member_clubs(self):
        league = LeagueFactory(name="SG Admin Form Refusal")
        relationship = TeamRelationship.objects.create(team=self.sg, league=league)
        form = TeamRelationshipAdminForm(
            data={
                "team": self.sg.pk,
                "league": league.pk,
                "additional_teams": [self.outside_team.pk],
                "lower_teams": [],
            },
            instance=relationship,
        )
        assert not form.is_valid()
        assert "additional_teams" in form.errors

    # query-assertion-exempt: admin form validation outcome; no extra query budget
    def test_admin_form_refuses_a_lower_team_outside_the_partners(self):
        league = LeagueFactory(name="SG Admin Lower Refusal")
        relationship = TeamRelationship.objects.create(team=self.sg, league=league)
        form = TeamRelationshipAdminForm(
            data={
                "team": self.sg.pk,
                "league": league.pk,
                "additional_teams": [self.member_team.pk],
                "lower_teams": [self.outside_team.pk],
            },
            instance=relationship,
        )
        assert not form.is_valid()
        assert "lower_teams" in form.errors


class TestSGLoanFlow(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.season = SeasonFactory(name="SG Season 2031")
        cls.main_league = LeagueFactory(name="SG Main League")
        cls.league_a = LeagueFactory(name="SG Lower League A")
        cls.league_b = LeagueFactory(name="SG Lower League B")
        cls.club_a = ClubFactory(name="Loan Club A")
        cls.club_b = ClubFactory(name="Loan Club B")
        cls.team_a = TeamFactory(
            name="Loan Team A", description="Loan Team A", club=cls.club_a
        )
        cls.team_b = TeamFactory(
            name="Loan Team B", description="Loan Team B", club=cls.club_b
        )
        cls.sg = TeamFactory(name="Loan SG", description="Loan SG", is_sg=True)
        cls.sg.sg_clubs.add(cls.club_a, cls.club_b)
        SeasonLeagueTeamFactory(
            season=cls.season, league=cls.main_league, teams=[cls.sg]
        )
        SeasonLeagueTeamFactory(
            season=cls.season, league=cls.league_a, teams=[cls.team_a]
        )
        SeasonLeagueTeamFactory(
            season=cls.season, league=cls.league_b, teams=[cls.team_b]
        )
        cls.gameday = GamedayFactory(season=cls.season, league=cls.main_league)
        EligibilityRuleFactory(
            league=cls.main_league,
            eligible_in=[cls.main_league],
            max_gamedays=99,
            minimum_player_strength=0,
        )
        EligibilityRuleFactory(
            league=cls.league_a,
            eligible_in=[cls.main_league],
            max_gamedays=99,
            minimum_player_strength=0,
        )
        EligibilityRuleFactory(
            league=cls.league_b,
            eligible_in=[cls.main_league],
            max_gamedays=99,
            minimum_player_strength=0,
        )
        cls.relationship = TeamRelationship.objects.create(
            team=cls.sg, league=cls.main_league
        )
        cls.relationship.additional_teams.add(cls.team_a, cls.team_b)
        cls.relationship.lower_teams.add(cls.team_b)
        TeamRelationship.objects.create(team=cls.team_a, league=cls.league_a)
        TeamRelationship.objects.create(team=cls.team_b, league=cls.league_b)
        cls.player_a = PlayerlistFactory(
            team=cls.team_a,
            season=cls.season,
            joined_on=date(2025, 1, 1),
            jersey_number=4,
            player__person__first_name="Anna",
            player__person__last_name="Alpha",
        )
        cls.player_b = PlayerlistFactory(
            team=cls.team_b,
            season=cls.season,
            joined_on=date(2025, 1, 1),
            jersey_number=5,
            player__person__first_name="Berta",
            player__person__last_name="Beta",
        )

    def test_roster_lists_member_club_players_as_loan_teams(self):
        service = PasscheckService(UserRequestPermission(is_staff=True, is_user=True))
        with self.assertNumQueries(19):
            payload = service.get_roster_with_validation(self.sg.pk, self.gameday.pk)
        assert [team["name"] for team in payload["additionalTeams"]] == [
            "Loan Team A",
            "Loan Team B",
        ]
        ids = {
            row["id"] for team in payload["additionalTeams"] for row in team["roster"]
        }
        assert ids == {self.player_a.pk, self.player_b.pk}

    def test_selection_writes_and_clears_member_club_players_without_transfer(self):
        user = User.objects.create_user("sg-loan-writer")
        with self.assertNumQueries(13):
            PasscheckServicePlayers().create_roster_and_passcheck_verification(
                self.sg.pk,
                self.gameday.pk,
                user,
                {
                    "official_name": "Ref",
                    "roster": [{"id": self.player_a.pk, "jersey_number": 7}],
                },
            )
        assert PlayerlistGameday.objects.filter(
            playerlist=self.player_a, gameday=self.gameday
        ).exists()
        assert PasscheckVerification.objects.filter(
            team=self.sg, gameday=self.gameday
        ).exists()
        assert not PlayerlistTransfer.objects.exists()
        assert not PlayerBan.objects.exists()

        with self.assertNumQueries(7):
            PasscheckServicePlayers().create_roster_and_passcheck_verification(
                self.sg.pk,
                self.gameday.pk,
                user,
                {"official_name": "Ref", "roster": []},
            )
        assert not PlayerlistGameday.objects.filter(gameday=self.gameday).exists()
        assert not PlayerlistTransfer.objects.exists()
        assert not PlayerBan.objects.exists()


class TestNonSGSelectionWriteScope(TestCase):
    def test_saving_a_lower_team_keeps_the_upper_teams_selection(self):
        season = SeasonFactory(name="Non-SG Scope Season")
        league = LeagueFactory(name="Non-SG Scope League")
        club = ClubFactory(name="Non-SG Scope Club")
        upper = TeamFactory(
            name="Non-SG Scope Upper", description="Non-SG Scope Upper", club=club
        )
        lower = TeamFactory(
            name="Non-SG Scope Lower", description="Non-SG Scope Lower", club=club
        )
        relationship = TeamRelationship.objects.create(team=upper, league=league)
        relationship.additional_teams.add(lower)
        gameday = GamedayFactory(season=season, league=league)
        upper_row = PlayerlistFactory(team=upper, season=season, jersey_number=8)
        lower_row = PlayerlistFactory(team=lower, season=season, jersey_number=9)
        PlayerlistGameday.objects.create(
            playerlist=upper_row, gameday=gameday, gameday_jersey=8
        )
        user = User.objects.create_user("non-sg-scope-writer")

        with self.assertNumQueries(13):
            PasscheckServicePlayers().create_roster_and_passcheck_verification(
                lower.pk,
                gameday.pk,
                user,
                {
                    "official_name": "Ref",
                    "roster": [{"id": lower_row.pk, "jersey_number": 9}],
                },
            )
        assert PlayerlistGameday.objects.filter(
            playerlist=upper_row, gameday=gameday
        ).exists()
        assert PlayerlistGameday.objects.filter(
            playerlist=lower_row, gameday=gameday
        ).exists()

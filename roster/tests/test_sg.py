"""Spielgemeinschaft (SG) transfer classification and ban regression tests (#3243)."""

from datetime import date

from django.test import TestCase

from gamedays.models import Club, Person
from gamedays.tests.setup_factories.factories import (
    ClubFactory,
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
)
from passcheck.models import EligibilityRule
from roster.models import PlayerBan
from roster.service.transfer_ban_service import (
    TransferBanService,
    TransferClassifier,
)
from roster.tests.setup_factories.ban_setup import create_ban_scenario
from roster.tests.setup_factories.factories_roster import PlayerlistFactory

DAYS = [date(2030, 1, 10), date(2030, 1, 20), date(2030, 2, 1), date(2030, 2, 10)]


class TestSGTransferRules(TestCase):
    def setUp(self):
        self.club_a = ClubFactory(name="SG Transfer Club A")
        self.club_b = ClubFactory(name="SG Transfer Club B")
        self.sg = TeamFactory(
            name="SG Transfer Loan", description="SG Transfer Loan", is_sg=True
        )
        self.sg.sg_clubs.add(self.club_a, self.club_b)

    def test_move_between_member_clubs_of_one_sg_is_still_a_transfer_with_ban(self):
        scenario = create_ban_scenario(receiving_dates=DAYS)
        scenario.source_team.club = self.club_a
        scenario.source_team.save(update_fields=["club"])
        scenario.receiving_team.club = self.club_b
        scenario.receiving_team.save(update_fields=["club"])

        with self.assertNumQueries(11):
            quote = TransferBanService(scenario.transfer).quote()
        assert quote.is_transfer is True
        assert quote.ban_gamedays == 3
        assert quote.ban_end == DAYS[2]
        assert "Anderer Verein" in quote.reason

    def test_a_loan_into_the_sg_is_no_transfer_and_creates_no_ban(self):
        scenario = create_ban_scenario(receiving_dates=DAYS)
        scenario.source_team.club = self.club_a
        scenario.source_team.save(update_fields=["club"])
        scenario.receiving_team.is_sg = True
        scenario.receiving_team.club = None
        scenario.receiving_team.save(update_fields=["is_sg", "club"])
        scenario.receiving_team.sg_clubs.add(self.club_a, self.club_b)

        with self.assertNumQueries(11):
            quote = TransferBanService(scenario.transfer).quote()
        assert quote.is_transfer is False
        assert quote.ban_gamedays == 0
        assert "SG-Leihe" in quote.reason
        assert TransferBanService(scenario.transfer).create_ban() is None
        assert not PlayerBan.objects.filter(player=scenario.player).exists()

    def test_a_move_from_the_sg_to_a_different_member_club_keeps_the_transfer_ban(
        self,
    ):
        scenario = create_ban_scenario(receiving_dates=DAYS)
        scenario.source_team.is_sg = True
        scenario.source_team.club = None
        scenario.source_team.save(update_fields=["is_sg", "club"])
        scenario.source_team.sg_clubs.add(self.club_a, self.club_b)
        scenario.receiving_team.club = self.club_a
        scenario.receiving_team.save(update_fields=["club"])
        home_team = TeamFactory(
            name="SG Home B", description="SG Home B", club=self.club_b
        )
        PlayerlistFactory(
            team=home_team,
            player=scenario.player,
            season=scenario.season,
            joined_on=date(2029, 1, 1),
            jersey_number=None,
        )

        with self.assertNumQueries(12):
            quote = TransferBanService(scenario.transfer).quote()
        assert quote.is_transfer is True
        assert quote.ban_gamedays == 3
        assert quote.ban_end == DAYS[2]
        assert "Anderer Verein" in quote.reason
        assert "SG-Leihe" not in quote.reason

    def test_a_move_from_the_sg_to_the_players_home_club_is_a_loan(self):
        season = SeasonFactory(name="SG Loan Return Home 2031")
        league = LeagueFactory(name="SG Loan Return League")
        source = TeamFactory(
            name="SG Loan Home Source",
            description="SG Loan Home Source",
            is_sg=True,
        )
        source.sg_clubs.add(self.club_a, self.club_b)
        target = TeamFactory(
            name="SG Loan Home Target",
            description="SG Loan Home Target",
            club=self.club_b,
        )
        home_team = TeamFactory(
            name="SG Loan Home Team", description="SG Loan Home Team", club=self.club_b
        )
        SeasonLeagueTeamFactory(season=season, league=league, teams=[source, target])
        row = PlayerlistFactory(team=source, season=season)
        PlayerlistFactory(
            team=home_team,
            player=row.player,
            season=season,
            joined_on=date(2029, 1, 1),
            jersey_number=None,
        )

        with self.assertNumQueries(7):
            is_transfer, reason = TransferClassifier.classify(row, target)
        assert is_transfer is False
        assert "SG-Leihe" in reason

    def test_a_move_from_the_sg_without_a_home_club_is_a_transfer(self):
        season = SeasonFactory(name="SG Loan No Home 2031")
        league = LeagueFactory(name="SG Loan No Home League")
        source = TeamFactory(
            name="SG Loan No Home Source",
            description="SG Loan No Home Source",
            is_sg=True,
        )
        source.sg_clubs.add(self.club_a, self.club_b)
        target = TeamFactory(
            name="SG Loan No Home Target",
            description="SG Loan No Home Target",
            club=self.club_a,
        )
        SeasonLeagueTeamFactory(season=season, league=league, teams=[source, target])
        row = PlayerlistFactory(team=source, season=season)

        with self.assertNumQueries(7):
            is_transfer, reason = TransferClassifier.classify(row, target)
        assert is_transfer is True
        assert "Anderer Verein" in reason

    def test_a_move_from_the_sg_without_a_season_uses_the_active_home_club(self):
        season = SeasonFactory(name="SG Loan No Season 2031")
        league = LeagueFactory(name="SG Loan No Season League")
        source = TeamFactory(
            name="SG Loan No Season Source",
            description="SG Loan No Season Source",
            is_sg=True,
        )
        source.sg_clubs.add(self.club_a, self.club_b)
        target = TeamFactory(
            name="SG Loan No Season Target",
            description="SG Loan No Season Target",
            club=self.club_b,
        )
        home_team = TeamFactory(
            name="SG Loan No Season Home",
            description="SG Loan No Season Home",
            club=self.club_b,
        )
        SeasonLeagueTeamFactory(season=season, league=league, teams=[source, target])
        row = PlayerlistFactory(team=source, season=None)
        PlayerlistFactory(
            team=home_team,
            player=row.player,
            season=season,
            joined_on=date(2029, 1, 1),
            jersey_number=None,
        )

        with self.assertNumQueries(5):
            is_transfer, reason = TransferClassifier.classify(row, target)
        assert is_transfer is False
        assert "SG-Leihe" in reason

    def test_a_move_from_the_sg_falls_back_to_an_active_other_season_home_club(
        self,
    ):
        season = SeasonFactory(name="SG Loan Other Season 2031")
        older = SeasonFactory(name="SG Loan Older Season 2030")
        league = LeagueFactory(name="SG Loan Other Season League")
        source = TeamFactory(
            name="SG Loan Other Season Source",
            description="SG Loan Other Season Source",
            is_sg=True,
        )
        source.sg_clubs.add(self.club_a, self.club_b)
        target = TeamFactory(
            name="SG Loan Other Season Target",
            description="SG Loan Other Season Target",
            club=self.club_b,
        )
        home_team = TeamFactory(
            name="SG Loan Other Season Home",
            description="SG Loan Other Season Home",
            club=self.club_b,
        )
        SeasonLeagueTeamFactory(season=season, league=league, teams=[source, target])
        row = PlayerlistFactory(team=source, season=season)
        PlayerlistFactory(
            team=home_team,
            player=row.player,
            season=older,
            joined_on=date(2029, 1, 1),
            jersey_number=None,
        )

        with self.assertNumQueries(7):
            is_transfer, reason = TransferClassifier.classify(row, target)
        assert is_transfer is False
        assert "SG-Leihe" in reason

    def test_a_move_inside_the_players_own_club_keeps_the_section_59_rule(self):
        season = SeasonFactory(name="SG Own Club 2031")
        lower = LeagueFactory(name="SG Own Lower")
        higher = LeagueFactory(name="SG Own Higher")
        source = TeamFactory(name="SG Own Youth", club=self.club_a)
        target = TeamFactory(name="SG Own Adults", club=self.club_a)
        SeasonLeagueTeamFactory(season=season, league=lower, teams=[source])
        SeasonLeagueTeamFactory(season=season, league=higher, teams=[target])
        rule = EligibilityRule.objects.create(
            league=higher, max_gamedays=3, minimum_player_strength=0
        )
        rule.eligible_in.add(lower)
        row = PlayerlistFactory(
            team=source,
            season=season,
            player__person__sex=Person.MALE,
        )
        # Both teams' clubs are member clubs of an SG: that must not change
        # the §59 same-club rule.
        with self.assertNumQueries(6):
            is_transfer, reason = TransferClassifier.classify(row, target)
        assert is_transfer is False
        assert "Vereinsinterner Aufstieg" in reason

    def test_a_loan_from_the_sg_to_an_outside_club_is_a_normal_transfer(self):
        season = SeasonFactory(name="SG Loan Outside 2031")
        league = LeagueFactory(name="SG Loan Outside League")
        source = TeamFactory(
            name="SG Loan Outside Source",
            description="SG Loan Outside Source",
            is_sg=True,
        )
        source.sg_clubs.add(self.club_a, self.club_b)
        target = TeamFactory(
            name="SG Loan Outside Target",
            description="SG Loan Outside Target",
            club=ClubFactory(name="SG Loan Outside Club C"),
        )
        SeasonLeagueTeamFactory(season=season, league=league, teams=[source, target])
        row = PlayerlistFactory(team=source, season=season)

        with self.assertNumQueries(6):
            is_transfer, reason = TransferClassifier.classify(row, target)
        assert is_transfer is True
        assert "Anderer Verein" in reason

    def test_a_transfer_without_a_season_gets_no_ban(self):
        scenario = create_ban_scenario(receiving_dates=DAYS)
        scenario.roster_row.season = None
        scenario.roster_row.save(update_fields=["season"])
        scenario.transfer.season = None
        scenario.transfer.save(update_fields=["season"])
        scenario.transfer.current_team = scenario.roster_row
        with self.assertNumQueries(5):
            quote = TransferBanService(scenario.transfer).quote()
        assert quote.is_transfer is True
        assert quote.ban_gamedays == 0
        assert "Keine Saison" in quote.reason

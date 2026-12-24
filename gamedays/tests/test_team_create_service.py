"""Service guards for creating a team through the league-manager form."""

import pytest
from django.test import TestCase

from gamedays.models import Club, SeasonLeagueTeam
from gamedays.service.team_leave_rename_service import (
    TeamLeaveRenameError,
    create_team_for_club,
)
from gamedays.tests.setup_factories.factories import (
    ClubFactory,
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
)


class TestCreateTeamForClubGuards(TestCase):
    def _league_with_season(self):
        league = LeagueFactory()
        season = SeasonFactory(name="2031")
        SeasonLeagueTeamFactory(season=season, league=league)
        return league

    # query-assertion-exempt: validation outcome; no query budget
    def test_requires_a_league(self):
        with pytest.raises(TeamLeaveRenameError):
            create_team_for_club(None, league=None)

    # query-assertion-exempt: validation outcome; no query budget
    def test_requires_a_league_with_a_current_season(self):
        league = LeagueFactory()
        with pytest.raises(TeamLeaveRenameError):
            create_team_for_club(None, league=league)

    # query-assertion-exempt: validation outcome; no query budget
    def test_rejects_an_existing_and_a_new_club_together(self):
        league = self._league_with_season()
        with pytest.raises(TeamLeaveRenameError):
            create_team_for_club(
                None,
                league=league,
                destination_club=ClubFactory(),
                new_club_data={"name": "Neuer Verein"},
            )

    # query-assertion-exempt: validation outcome; no query budget
    def test_requires_a_club_target(self):
        league = self._league_with_season()
        with pytest.raises(TeamLeaveRenameError):
            create_team_for_club(None, league=league)

    # query-assertion-exempt: validation outcome; no query budget
    def test_rejects_an_unsaved_or_missing_destination_club(self):
        league = self._league_with_season()
        with pytest.raises(TeamLeaveRenameError):
            create_team_for_club(
                None,
                league=league,
                destination_club=Club(name="Unsaved Club"),
            )
        with pytest.raises(TeamLeaveRenameError):
            create_team_for_club(
                None,
                league=league,
                destination_club=Club(pk=999999, name="Missing Club"),
            )

    # query-assertion-exempt: successful team creation outcome; query budget covered by view tests
    def test_creates_team_in_an_existing_club_and_current_season(self):
        league = self._league_with_season()
        club = ClubFactory(name="Zielverein")

        team = create_team_for_club(
            None,
            league=league,
            destination_club=club,
            new_name="Neues Team",
            new_description="Neues Team Lang",
            new_display_name="Neues Brand",
            location="Augsburg",
            category="adults",
        )

        assert team.club == club
        assert team.association_id == club.association_id
        assert team.name == "Neues Team"
        assert team.description == "Neues Team Lang"
        assert team.display_name == "Neues Brand"
        assert team.location == "Augsburg"
        assert team.category == "adults"
        row = SeasonLeagueTeam.objects.get(season__slug="2031", league=league)
        assert team in row.teams.all()

    # query-assertion-exempt: successful team creation outcome; query budget covered by view tests
    def test_creates_team_with_a_new_club(self):
        league = self._league_with_season()

        team = create_team_for_club(
            None,
            league=league,
            new_club_data={
                "name": "Neuer Verein",
                "homepage": "https://neu.example",
                "city": "Augsburg",
            },
            new_name="Neues Team",
            new_description="Neues Team Lang",
            new_display_name="",
        )

        club = Club.objects.get(name="Neuer Verein")
        assert club.homepage == "https://neu.example"
        assert club.city == "Augsburg"
        assert team.club == club
        assert team.association_id == club.association_id
        row = SeasonLeagueTeam.objects.get(season__slug="2031", league=league)
        assert team in row.teams.all()

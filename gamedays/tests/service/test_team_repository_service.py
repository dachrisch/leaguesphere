"""Shared club/team directory for the roster and officials pickers."""

from django.core.cache import cache
from django.test import TestCase

from gamedays.models import Club
from gamedays.service.team_repository_service import (
    ALL_TEAMS_CACHE_KEY,
    TeamRepositoryService,
    build_club_directory,
)
from gamedays.service.sg_service import set_sg_clubs
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import (
    ClubFactory,
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
)


class TestClubDirectory(TestCase):
    def setUp(self):
        cache.clear()

    def tearDown(self):
        cache.clear()

    # query-assertion-exempt: directory grouping outcome; the flat query count is pinned below
    def test_groups_visible_teams_by_club_and_hides_dummy(self):
        league = LeagueFactory(name="Kreisliga", slug="kreisliga")
        league_second = LeagueFactory(name="Bezirksliga", slug="bezirksliga")
        league_old = LeagueFactory(name="Alte Liga", slug="alte-liga")
        season = SeasonFactory(name="2031")
        season.slug = "2031"
        season.save()
        old_season = SeasonFactory(name="2030")
        old_season.slug = "2030"
        old_season.save()
        club = ClubFactory(name="Adler Verein")
        shown = TeamFactory(
            name="Adler Herren",
            description="Adler Herren Team",
            display_name="Adler Herren Anzeige",
            club=club,
        )
        fallback = TeamFactory(
            name="Adler Damen",
            description="Adler Damen Team",
            club=club,
        )
        SeasonLeagueTeamFactory(season=season, league=league, teams=[shown, fallback])
        SeasonLeagueTeamFactory(season=season, league=league_second, teams=[shown])
        SeasonLeagueTeamFactory(season=old_season, league=league_old, teams=[shown])
        dummy_club = Club.objects.create(name="dummy", slug="dummy")
        TeamFactory(
            name="Dummy Team",
            description="Dummy Team",
            location="dummy",
            club=dummy_club,
        )
        TeamFactory(
            name="Dummy In Real Club",
            description="Dummy In Real Club",
            location="dummy",
            club=club,
        )

        cards = build_club_directory()

        assert [card.club.name for card in cards] == ["Adler Verein"]
        members = {member.team.pk: member for member in cards[0].teams}
        assert set(members) == {shown.pk, fallback.pk}
        assert members[shown.pk].display_name == "Adler Herren Anzeige"
        assert members[fallback.pk].display_name == "Adler Damen Team"
        assert members[shown.pk].leagues == ("Bezirksliga", "Kreisliga")
        assert members[fallback.pk].leagues == ("Kreisliga",)

    # query-assertion-exempt: SG grouping outcome; directory queries are flat in the test below
    def test_groups_sg_team_for_every_member_club(self):
        club_a = ClubFactory(name="Club A")
        club_b = ClubFactory(name="Club B")
        sg = TeamFactory(
            name="SG Team",
            description="SG Team",
            location="x",
            is_sg=True,
        )
        set_sg_clubs(sg, [club_a, club_b], actor=None)

        cards = build_club_directory()

        by_club = {card.club.name: [m.team.pk for m in card.teams] for card in cards}
        assert by_club == {"Club A": [sg.pk], "Club B": [sg.pk]}

    def test_empty_database_builds_no_cards_in_two_queries(self):
        with self.assertNumQueries(2):
            assert build_club_directory() == []

    # query-assertion-exempt: directory flattening outcome; the flat query budget is pinned above
    def test_get_all_teams_flattens_visible_directory_sorted(self):
        club = ClubFactory(name="Flatten Club")
        zeta = TeamFactory(name="Zeta", description="Zeta", club=club)
        alpha = TeamFactory(name="Alpha", description="Alpha", club=club)
        dummy_club = Club.objects.create(name="dummy", slug="dummy")
        TeamFactory(
            name="Hidden",
            description="Hidden",
            location="dummy",
            club=dummy_club,
        )

        assert TeamRepositoryService.get_all_teams() == [alpha, zeta]

    # query-assertion-exempt: empty directory outcome; the flat query budget is pinned above
    def test_get_all_teams_empty_directory(self):
        assert TeamRepositoryService.get_all_teams() == []

    # query-assertion-exempt: cache reuse outcome; the cold/warm query counts are pinned in test_official_service
    def test_directory_round_trips_through_the_all_teams_cache(self):
        TeamFactory(name="Team A", description="Team A")
        cards = TeamRepositoryService.get_club_directory()
        assert cache.get(ALL_TEAMS_CACHE_KEY) == cards
        with self.assertNumQueries(0):
            assert TeamRepositoryService.get_club_directory() == cards


class TestTeamRepositoryService(TestCase):
    # query-assertion-exempt: legacy description lookup outcome; unchanged test preserved
    def test_get_description(self):
        team = DBSetup().create_teams("E", 1)[0]
        team_repo_service = TeamRepositoryService(team.pk)
        assert team_repo_service.get_team_description() == "EEEEEEE1"

    # query-assertion-exempt: legacy id lookup outcome; unchanged test preserved
    def test_get_team_id(self):
        team = DBSetup().create_teams("E", 1)[0]
        team_repo_service = TeamRepositoryService(team.pk)
        assert team_repo_service.get_team_id() == team.pk

    def test_query_count_does_not_scale_with_number_of_clubs_or_teams(self):
        def build(index):
            club = ClubFactory(name=f"Club {index}")
            TeamFactory(
                name=f"Team {index}",
                description=f"Team {index}",
                club=club,
            )

        build(0)
        with self.assertNumQueries(3):
            build_club_directory()
        for index in range(1, 15):
            build(index)
        with self.assertNumQueries(3):
            build_club_directory()

"""Query shape of the club roster metrics shared with the club page."""

from django.test import TestCase
from django.urls import reverse

from gamedays.models import SeasonLeagueTeam
from gamedays.tests.setup_factories.factories import (
    LeagueFactory,
    SeasonFactory,
    TeamFactory,
)
from league_table.constants import LEAGUE_TABLE_OVERALL_TABLE_BY_SLUG_AND_LEAGUE
from roster.service.club_roster_metrics import LeagueBadge, team_leagues


class TeamLeaguesTest(TestCase):
    def test_empty_inputs_return_no_badges_without_a_query(self):
        with self.assertNumQueries(0):
            assert team_leagues([], {}) == {}

        team = TeamFactory(name="Badge Team", description="Badge Team")
        with self.assertNumQueries(0):
            assert team_leagues([team.pk], {}) == {}

    def test_only_the_teams_current_season_leagues_become_linked_badges(self):
        team = TeamFactory(name="Badge Team", description="Badge Team")
        current = SeasonFactory(name="2040")
        current.slug = "2040"
        current.save()
        older = SeasonFactory(name="2039")
        older.slug = "2039"
        older.save()
        current_league = LeagueFactory(name="Aktuelle Liga")
        current_league.slug = "aktuelle-liga"
        current_league.save()
        second_live_league = LeagueFactory(name="Zweite Liga")
        second_live_league.slug = "zweite-liga"
        second_live_league.save()
        old_league = LeagueFactory(name="Alte Liga")
        old_league.slug = "alte-liga"
        old_league.save()
        other_team = TeamFactory(
            name="Badge Team Other", description="Badge Team Other"
        )
        SeasonLeagueTeam.objects.create(
            season=current, league=current_league
        ).teams.add(team, other_team)
        SeasonLeagueTeam.objects.create(
            season=current, league=second_live_league
        ).teams.add(team)
        SeasonLeagueTeam.objects.create(season=older, league=old_league).teams.add(team)

        with self.assertNumQueries(1):
            badges = team_leagues(
                [team.pk, other_team.pk],
                {team.pk: current.pk, other_team.pk: older.pk},
            )

        assert badges == {
            team.pk: (
                LeagueBadge(
                    name="Aktuelle Liga",
                    url=reverse(
                        LEAGUE_TABLE_OVERALL_TABLE_BY_SLUG_AND_LEAGUE,
                        kwargs={"league": "aktuelle-liga", "season": "2040"},
                    ),
                ),
                LeagueBadge(
                    name="Zweite Liga",
                    url=reverse(
                        LEAGUE_TABLE_OVERALL_TABLE_BY_SLUG_AND_LEAGUE,
                        kwargs={"league": "zweite-liga", "season": "2040"},
                    ),
                ),
            )
        }

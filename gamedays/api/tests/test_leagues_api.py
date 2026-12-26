from rest_framework import status
from rest_framework.test import APITestCase

from gamedays.api.gameday_views import LeagueViewSet
from gamedays.models import SeasonLeagueTeam
from gamedays.tests.setup_factories.factories import LeagueFactory, SeasonFactory


class LeagueListApiTest(APITestCase):
    """`/api/leagues/` is the slug directory for API consumers: slugs are
    required by `/api/liveticker/?league=<slug>` and
    `/api/league-table/<slug>/`, but several slugs are hand-set and cannot be
    derived from the league name (e.g. `dffl` for the DKB DFFL).
    """

    # query-assertion-exempt: pre-existing test, see the note in its body
    def test_league_list_returns_slug_for_each_league(self):
        LeagueFactory(name="DKB DFFL", slug="dffl")
        LeagueFactory(name="Flag Football Bundesliga")

        # No assertNumQueries here: global middleware (db guard,
        # maintenance mode) adds constant per-request queries. The endpoint's own
        # two queries are asserted below.
        response = self.client.get("/api/leagues/")

        assert response.status_code == status.HTTP_200_OK
        for item in response.data:
            assert "slug" in item, f"league {item['name']} has no slug"
        by_name = {item["name"]: item for item in response.data}
        assert by_name["DKB DFFL"]["slug"] == "dffl"
        assert by_name["Flag Football Bundesliga"]["slug"] == "flag-football-bundesliga"

    def test_league_names_the_seasons_it_has_teams_for(self):
        """The Designer preselects a league of the chosen season."""
        season = SeasonFactory()
        in_season = LeagueFactory(name="In season")
        LeagueFactory(name="Not in season")
        SeasonLeagueTeam.objects.create(season=season, league=in_season)

        # The leagues and, prefetched, their team assignments.
        with self.assertNumQueries(2):
            leagues = LeagueViewSet.serializer_class(
                LeagueViewSet.queryset.all(), many=True
            ).data

        assert {league["name"]: league["season_ids"] for league in leagues} == {
            "In season": [season.pk],
            "Not in season": [],
        }

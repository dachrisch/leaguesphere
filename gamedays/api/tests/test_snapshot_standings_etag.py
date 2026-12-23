"""Snapshot standings ETag freshness for team name-history edits (#3266)."""

from datetime import date

from django.core.cache import caches
from django.test import override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from gamedays.api.tests.test_snapshot import LOC_MEM_CACHES, SNAPSHOT_URL
from gamedays.models import Gameday, Gameinfo, SeasonLeagueTeam, TeamNameHistory
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    GameresultFactory,
    LeagueFactory,
    SeasonFactory,
    TeamFactory,
)
from league_table.models import LeagueRulesetTieBreak
from league_table.tests.setup_factories.factories_leaguetable import (
    LeagueSeasonConfigFactory,
    TieBreakStepFactory,
)


@override_settings(CACHES=LOC_MEM_CACHES)
class SnapshotStandingsNameHistoryEtagTest(APITestCase):
    def setUp(self):
        caches["snapshot"].clear()
        caches["default"].clear()
        config = LeagueSeasonConfigFactory(
            league=LeagueFactory(name="Liga"), season=SeasonFactory(name="2032")
        )
        self.config = config
        self.league = config.league
        self.season = config.season
        config.leagues_for_league_points.add(self.league)
        LeagueRulesetTieBreak.objects.create(
            ruleset=config.ruleset,
            step=TieBreakStepFactory(key="win_quotient"),
            order=0,
        )
        self.home = TeamFactory(name="Titans", description="Titans Club")
        self.away = TeamFactory(name="Sharks", description="Sharks Club")
        membership = SeasonLeagueTeam.objects.create(
            season=self.season, league=self.league
        )
        membership.teams.add(self.home, self.away)
        gameday = GamedayFactory(
            league=self.league,
            season=self.season,
            status=Gameday.STATUS_PUBLISHED,
        )
        self.gameday = gameday
        game = GameinfoFactory(
            gameday=gameday,
            officials=self.home,
            status=Gameinfo.STATUS_COMPLETED,
            standing="Gruppe 1",
        )
        GameresultFactory(gameinfo=game, team=self.home, isHome=True, fh=20, sh=0, pa=0)
        GameresultFactory(
            gameinfo=game, team=self.away, isHome=False, fh=0, sh=0, pa=20
        )
        self.params = {
            "include": "standings",
            "team": [str(self.home.pk)],
            "season": [str(self.season.pk)],
        }

    # query-assertion-exempt: snapshot ETag freshness contract
    def test_name_history_change_changes_standings_etag(self):
        first = self.client.get(SNAPSHOT_URL, self.params)
        assert first.status_code == status.HTTP_200_OK
        TeamNameHistory.objects.create(
            team=self.home,
            description="Titans Old",
            name="Titans Old",
            valid_until=date(2030, 1, 1),
        )
        fresh = self.client.get(
            SNAPSHOT_URL, self.params, HTTP_IF_NONE_MATCH=first["ETag"]
        )
        assert fresh.status_code == status.HTTP_200_OK

    # query-assertion-exempt: snapshot ETag freshness contract
    def test_bridged_league_name_history_change_changes_standings_etag(self):
        bridged = LeagueFactory(name="Bezirksliga")
        self.config.leagues_for_league_points.add(bridged)
        bridged_membership = SeasonLeagueTeam.objects.create(
            season=self.season, league=bridged
        )
        bridged_team = TeamFactory(name="Bridged", description="Bridged Club")
        bridged_membership.teams.add(bridged_team)

        first = self.client.get(SNAPSHOT_URL, self.params)
        assert first.status_code == status.HTTP_200_OK
        TeamNameHistory.objects.create(
            team=bridged_team,
            description="Bridged Old",
            name="Bridged Old",
            valid_until=date(2030, 1, 1),
        )
        fresh = self.client.get(
            SNAPSHOT_URL, self.params, HTTP_IF_NONE_MATCH=first["ETag"]
        )
        assert fresh.status_code == status.HTTP_200_OK

    # query-assertion-exempt: snapshot ETag freshness contract
    def test_gameday_status_flip_changes_standings_etag(self):
        first = self.client.get(SNAPSHOT_URL, self.params)
        assert first.status_code == status.HTTP_200_OK
        # A draft gameday no longer ranks, so the served table changes even
        # though no result row was touched.
        self.gameday.status = Gameday.STATUS_DRAFT
        self.gameday.save(update_fields=["status"])
        fresh = self.client.get(
            SNAPSHOT_URL, self.params, HTTP_IF_NONE_MATCH=first["ETag"]
        )
        assert fresh.status_code == status.HTTP_200_OK

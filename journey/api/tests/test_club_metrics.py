"""Club metrics for the game-progress dashboard (#3244).

All metrics are computed at read time from existing tables. The endpoint is
read-only, query-count flat, hides drafts and exposes aggregates only (no
player names, pass numbers or private data).
"""

from datetime import time, timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from gamedays.models import (
    Club,
    Gameinfo,
    Gameday,
    GameOfficial,
    Gameresult,
    League,
    Season,
    SeasonLeagueTeam,
    Team,
    TeamCategory,
)
from gamedays.models.club import get_or_create_dummy_club
from gamedays.service.sg_service import set_sg_clubs
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    SeasonFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from league_table.models import LeagueSeasonConfig
from officials.models import (
    CrewPosition,
    Official,
    OfficialLicense,
    OfficialLicenseHistory,
)
from roster.models import Playerlist, SidelineRole
from roster.tests.setup_factories.factories_roster import PlayerlistFactory

URL = "/api/journey/club-metrics/"

# Filled in once the endpoint's fixed query budget is pinned; every query test
# uses the same constant so scaling rows can never grow the count.
EXPECTED_QUERIES = 14


def _team(name, description, *, club=None, category="", is_sg=False):
    return Team.objects.create(
        name=name,
        description=description,
        location="Augsburg",
        club=club,
        category=category,
        is_sg=is_sg,
    )


class ClubMetricsTestBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.today = timezone.now().date()
        cls.author = User.objects.create_user(username="club-metrics-author")
        cls.season = Season.objects.create(name="2026", slug="2026")
        cls.older_season = Season.objects.create(name="2025", slug="2025")
        cls.league = League.objects.create(name="Liga Nord", slug="liga-nord")
        cls.other_league = League.objects.create(name="Liga Süd", slug="liga-sued")
        cls.club = Club.objects.create(
            name="Augsburg Centurions",
            slug="augsburg-centurions",
            homepage="https://centurions.example",
            venue_name="Sportpark Süd",
            venue_street="Stadionallee 5",
        )
        cls.other_club = Club.objects.create(
            name="Other Club", slug="other-club", venue_name="Other Park"
        )
        cls.adults = _team(
            "AC Herren",
            "Augsburg Centurions Herren",
            club=cls.club,
            category=TeamCategory.ADULTS,
        )
        cls.youth = _team(
            "AC U13",
            "Augsburg Centurions U13",
            club=cls.club,
            category=TeamCategory.YOUTH_U13,
        )
        cls.sg = _team(
            "SG Nord",
            "SG Nord",
            category=TeamCategory.WOMEN,
            is_sg=True,
        )
        set_sg_clubs(cls.sg, [cls.club, cls.other_club], actor=None)
        cls.other_team = _team(
            "Other Herren",
            "Other Club Herren",
            club=cls.other_club,
            category=TeamCategory.ADULTS,
        )
        cls.registration = SeasonLeagueTeam.objects.create(
            season=cls.season, league=cls.league
        )
        cls.registration.teams.add(cls.adults, cls.youth, cls.sg, cls.other_team)
        cls.older_registration = SeasonLeagueTeam.objects.create(
            season=cls.older_season, league=cls.league
        )
        cls.older_registration.teams.add(cls.adults)
        # Reuse the Trainer row seeded by roster migration 0007: a bare
        # create() hits the unique name constraint on a migrated test DB.
        cls.trainer, _ = SidelineRole.objects.get_or_create(
            name="Trainer", defaults={"sort_order": 10}
        )
        cls.ref_one = Official.objects.create(
            first_name="Ref", last_name="One", team=cls.adults
        )
        cls.ref_two = Official.objects.create(
            first_name="Ref", last_name="Two", team=cls.sg
        )
        Official.objects.create(
            first_name="Other", last_name="Ref", team=cls.other_team
        )

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(self.author)
        pin_request_path_caches()

    def get(self, params=None, **extra):
        return self.client.get(URL, params or {}, **extra)

    def metrics(self, club=None, **params):
        params = dict(params)
        params["club"] = club.slug if club is not None else self.club.slug
        response = self.get(params)
        assert response.status_code == 200, response.content
        return response.json()


class ClubListAndResolutionTests(ClubMetricsTestBase):
    def test_anonymous_is_refused_and_authenticated_gets_the_club_list(self):
        anonymous = APIClient()
        assert anonymous.get(URL).status_code == 401
        response = self.get()
        assert response.status_code == 200
        payload = response.json()
        assert payload["club"] is None
        assert [row["slug"] for row in payload["clubs"]] == [
            "augsburg-centurions",
            "other-club",
        ]
        assert payload["window"]["start"] == str(self.today - timedelta(days=7))
        assert payload["window"]["end"] == str(self.today + timedelta(days=14))

    def test_the_dummy_club_is_not_offered(self):
        get_or_create_dummy_club()
        with self.assertNumQueries(2):
            payload = self.get().json()
        assert [row["slug"] for row in payload["clubs"]] == [
            "augsburg-centurions",
            "other-club",
        ]

    def test_club_can_be_selected_by_slug_or_id(self):
        by_slug = self.metrics(self.club)
        by_id = self.get({"club": self.club.pk}).json()
        assert by_slug["club"]["id"] == self.club.pk
        assert by_id["club"]["id"] == self.club.pk
        assert by_id["club"]["slug"] == self.club.slug

    def test_unknown_or_malformed_club_does_not_500(self):
        for raw in ("no-such-club", "999999", "²", "   "):
            response = self.get({"club": raw})
            assert response.status_code == 404, raw
            assert "detail" in response.json()

    def test_club_resolver_handles_missing_blank_and_valid_values(self):
        from gamedays.service.club_metrics import resolve_club

        with self.assertNumQueries(0):
            assert resolve_club(None) is None
            assert resolve_club("   ") is None
        with self.assertNumQueries(1):
            assert resolve_club(self.club.slug).pk == self.club.pk
        with self.assertNumQueries(1):
            assert resolve_club(str(self.club.pk)).pk == self.club.pk

    def test_numeric_slug_resolves_like_the_feed(self):
        from gamedays.service.club_metrics import resolve_club
        from journey.api.club_metrics import _find_club

        zeta = Club.objects.create(pk=9001, name="Zeta Verein", slug="zeta")
        Club.objects.create(name="Alpha Verein", slug="9001")
        clubs = list(Club.objects.order_by("name"))
        with self.assertNumQueries(0):
            by_metrics = _find_club(clubs, "9001")
        with self.assertNumQueries(1):
            by_feed = resolve_club("9001")
        assert by_metrics.pk == zeta.pk
        assert by_feed.pk == zeta.pk

    def test_write_methods_are_not_allowed(self):
        self.client.force_authenticate(self.author)
        with self.assertNumQueries(1):
            response = self.client.post(URL, {"club": self.club.slug})
        assert response.status_code == 405


class InWindowMetricsTests(ClubMetricsTestBase):
    def test_upcoming_gamedays_match_venue_name_or_street_and_hide_drafts(self):
        hosted_by_name = GamedayFactory(
            season=self.season,
            league=self.league,
            date=self.today + timedelta(days=2),
            name="Venue Name Day",
            address="Sportpark Süd, Tor 2",
            status=Gameday.STATUS_PUBLISHED,
        )
        hosted_by_street = GamedayFactory(
            season=self.season,
            league=self.league,
            date=self.today + timedelta(days=3),
            name="Venue Street Day",
            address="Stadionallee 5, 86159 Augsburg",
            status=Gameday.STATUS_PUBLISHED,
        )
        GamedayFactory(
            season=self.season,
            league=self.league,
            date=self.today + timedelta(days=4),
            name="Draft Day",
            address="Sportpark Süd",
            status=Gameday.STATUS_DRAFT,
        )
        GamedayFactory(
            season=self.season,
            league=self.league,
            date=self.today - timedelta(days=2),
            name="Past Day",
            address="Sportpark Süd",
            status=Gameday.STATUS_PUBLISHED,
        )
        GamedayFactory(
            season=self.season,
            league=self.league,
            date=self.today + timedelta(days=20),
            name="Too Far Day",
            address="Sportpark Süd",
            status=Gameday.STATUS_PUBLISHED,
        )
        GamedayFactory(
            season=self.season,
            league=self.league,
            date=self.today + timedelta(days=2),
            name="Elsewhere Day",
            address="Other Park",
            status=Gameday.STATUS_PUBLISHED,
        )

        payload = self.metrics()
        upcoming = payload["club"]["in_window"]["upcoming_gamedays"]
        assert [row["id"] for row in upcoming] == [
            hosted_by_name.pk,
            hosted_by_street.pk,
        ]
        assert upcoming[0]["name"] == "Venue Name Day"
        assert upcoming[0]["league_display"] == "Liga Nord"
        assert upcoming[0]["season_display"] == "2026"

    def test_games_involve_own_and_sg_teams_but_not_non_member_sg_club(self):
        gameday = GamedayFactory(
            season=self.season,
            league=self.league,
            date=self.today,
            status=Gameday.STATUS_PUBLISHED,
        )
        own_game = Gameinfo.objects.create(
            gameday=gameday,
            scheduled=time(10, 0),
            field=1,
            officials=self.adults,
            status="1. Halbzeit",
        )
        own_game.gameresult_set.create(team=self.adults, isHome=True)
        own_game.gameresult_set.create(team=self.other_team, isHome=False)
        sg_game = Gameinfo.objects.create(
            gameday=gameday,
            scheduled=time(11, 0),
            field=1,
            officials=self.adults,
            status=Gameinfo.STATUS_COMPLETED,
        )
        sg_game.gameresult_set.create(team=self.sg, isHome=True, fh=7, sh=7, pa=7)
        sg_game.gameresult_set.create(team=self.other_team, isHome=False)
        other_game = Gameinfo.objects.create(
            gameday=gameday,
            scheduled=time(12, 0),
            field=1,
            officials=self.adults,
            status=Gameinfo.STATUS_COMPLETED,
        )
        other_game.gameresult_set.create(team=self.other_team, isHome=True)
        other_game.gameresult_set.create(
            team=_team(
                "Foreign", "Foreign Team", club=Club.objects.create(name="Third")
            ),
            isHome=False,
        )

        with self.assertNumQueries(14):
            payload = self.metrics()
        in_window = payload["club"]["in_window"]
        assert in_window["live_games"] == 1
        assert in_window["recent_results"] == 1

        other_payload = self.metrics(self.other_club)
        other_in_window = other_payload["club"]["in_window"]
        # Other Club co-owns the SG, so it sees the SG game and its own team's
        # games (including the live game against the Centurions).
        assert other_in_window["live_games"] == 1
        assert other_in_window["recent_results"] == 2

        outsider = Club.objects.create(name="Outsider", slug="outsider")
        outsider_in_window = self.metrics(outsider)["club"]["in_window"]
        assert outsider_in_window["live_games"] == 0
        assert outsider_in_window["recent_results"] == 0

    def test_draft_gameday_games_are_not_counted(self):
        draft = GamedayFactory(
            season=self.season,
            league=self.league,
            date=self.today,
            status=Gameday.STATUS_DRAFT,
        )
        game = Gameinfo.objects.create(
            gameday=draft,
            scheduled=time(10, 0),
            field=1,
            officials=self.adults,
            status=Gameinfo.STATUS_COMPLETED,
        )
        game.gameresult_set.create(team=self.adults, isHome=True, fh=7, sh=0, pa=0)
        game.gameresult_set.create(team=self.other_team, isHome=False)

        with self.assertNumQueries(10):
            payload = self.metrics()
        assert payload["club"]["in_window"]["live_games"] == 0
        assert payload["club"]["in_window"]["recent_results"] == 0

    def test_referee_coverage_uses_required_crew_positions_and_compliance(self):
        gameday = GamedayFactory(
            season=self.season,
            league=self.league,
            date=self.today,
            status=Gameday.STATUS_PUBLISHED,
        )
        game = Gameinfo.objects.create(
            gameday=gameday,
            scheduled=time(10, 0),
            field=1,
            officials=self.adults,
            status=Gameinfo.STATUS_COMPLETED,
        )
        game.gameresult_set.create(team=self.adults, isHome=True, fh=7, sh=0, pa=0)
        game.gameresult_set.create(team=self.other_team, isHome=False)
        # One required default slot is filled, one optional Scorecard Judge is
        # filled and does not count towards the required crew.
        GameOfficial.objects.create(
            gameinfo=game, official=self.ref_one, position="Referee"
        )
        GameOfficial.objects.create(
            gameinfo=game, official=self.ref_two, position="Scorecard Judge"
        )
        # A league override relabels/reorders a slot and adds a required one.
        CrewPosition.objects.create(
            league=self.league,
            position="Referee",
            label="Head Referee",
            order=2,
            required=True,
        )
        CrewPosition.objects.create(
            league=self.league,
            position="Extra",
            label="Extra",
            order=9,
            required=True,
        )
        LeagueSeasonConfig.objects.create(
            league=self.league,
            season=self.season,
            check_officials_automatically=True,
            min_officials_per_game=1,
        )
        license_f1, _ = OfficialLicense.objects.get_or_create(
            pk=1, defaults={"name": "F1"}
        )
        OfficialLicenseHistory.objects.create(
            official=self.ref_one,
            license=license_f1,
            created_at=self.today - timedelta(days=30),
        )

        with self.assertNumQueries(18):
            coverage = self.metrics()["club"]["in_window"]["referee_coverage"]
        assert coverage["games"] == 1
        # Defaults (4 required) + one added required override = 5 required.
        assert coverage["required_positions"] == 5
        assert coverage["assigned_positions"] == 1
        assert coverage["fully_covered_games"] == 0
        assert coverage["coverage_rate"] == 20.0
        assert coverage["license_checked_games"] == 1
        assert coverage["license_compliant_games"] == 1

    def test_referee_coverage_counts_fully_covered_and_non_compliant_games(self):
        gameday = GamedayFactory(
            season=self.season,
            league=self.league,
            date=self.today,
            status=Gameday.STATUS_PUBLISHED,
        )
        game = Gameinfo.objects.create(
            gameday=gameday,
            scheduled=time(10, 0),
            field=1,
            officials=self.adults,
            status=Gameinfo.STATUS_COMPLETED,
        )
        game.gameresult_set.create(team=self.adults, isHome=True, fh=7, sh=0, pa=0)
        game.gameresult_set.create(team=self.other_team, isHome=False)
        for position in ("Referee", "Down Judge", "Field Judge", "Side Judge"):
            GameOfficial.objects.create(
                gameinfo=game, official=self.ref_one, position=position
            )
        LeagueSeasonConfig.objects.create(
            league=self.league,
            season=self.season,
            check_officials_automatically=True,
            min_officials_per_game=1,
        )

        with self.assertNumQueries(18):
            coverage = self.metrics()["club"]["in_window"]["referee_coverage"]
        assert coverage["games"] == 1
        assert coverage["required_positions"] == 4
        assert coverage["assigned_positions"] == 4
        assert coverage["fully_covered_games"] == 1
        assert coverage["coverage_rate"] == 100.0
        assert coverage["license_checked_games"] == 1
        # No valid license history -> the checked game is not compliant.
        assert coverage["license_compliant_games"] == 0

    def test_no_games_in_window_has_zeroed_coverage(self):
        coverage = self.metrics()["club"]["in_window"]["referee_coverage"]
        assert coverage == {
            "games": 0,
            "required_positions": 0,
            "assigned_positions": 0,
            "fully_covered_games": 0,
            "coverage_rate": 0.0,
            "license_checked_games": 0,
            "license_compliant_games": 0,
        }


class SeasonAggregateTests(ClubMetricsTestBase):
    def _completed_game(self, home, away, *, home_score=(7, 0), away_score=(0, 0)):
        gameday = GamedayFactory(
            season=self.season,
            league=self.league,
            date=self.today - timedelta(days=3),
            status=Gameday.STATUS_PUBLISHED,
        )
        game = Gameinfo.objects.create(
            gameday=gameday,
            scheduled=time(10, 0),
            field=1,
            officials=self.adults,
            status=Gameinfo.STATUS_COMPLETED,
        )
        game.gameresult_set.create(
            team=home,
            isHome=True,
            fh=home_score[0],
            sh=home_score[1],
            pa=sum(away_score),
        )
        game.gameresult_set.create(
            team=away,
            isHome=False,
            fh=away_score[0],
            sh=away_score[1],
            pa=sum(home_score),
        )
        return game

    def test_categories_rosters_and_referees_include_sg_membership(self):
        PlayerlistFactory(team=self.adults, season=self.season, jersey_number=1)
        PlayerlistFactory(team=self.adults, season=self.season, jersey_number=2)
        PlayerlistFactory(
            team=self.adults,
            season=self.season,
            jersey_number=None,
            sideline_role=self.trainer,
        )
        PlayerlistFactory(team=self.youth, season=self.season, jersey_number=3)
        PlayerlistFactory(team=self.sg, season=self.season, jersey_number=4)
        PlayerlistFactory(team=self.other_team, season=self.season, jersey_number=5)
        PlayerlistFactory(team=self.adults, season=self.older_season, jersey_number=9)

        aggregates = self.metrics()["club"]["season_aggregates"]
        assert self.metrics()["club"]["season"] == {
            "id": self.season.pk,
            "name": "2026",
        }
        rows = {row["key"]: row for row in aggregates["categories"]}
        assert rows["adults"]["teams"] == 1
        assert rows["adults"]["players"] == 2
        assert rows["adults"]["sideline"] == 1
        assert rows["youth"]["teams"] == 1
        assert rows["youth"]["players"] == 1
        assert rows["women"]["teams"] == 1
        assert rows["women"]["players"] == 1
        assert "unknown" not in rows
        assert aggregates["referees"] == 2

    def test_unknown_category_row_appears_only_when_used(self):
        _team("AC Ohne", "Augsburg Centurions Ohne", club=self.club, category="")
        rows = {
            row["key"]
            for row in self.metrics()["club"]["season_aggregates"]["categories"]
        }
        assert "unknown" in rows

    def test_wlt_and_points_include_own_and_sg_teams_without_double_counting(self):
        # Own team wins 14:7.
        self._completed_game(
            self.adults, self.other_team, home_score=(7, 7), away_score=(7, 0)
        )
        # SG team loses 0:7.
        self._completed_game(
            self.sg, self.other_team, home_score=(0, 0), away_score=(7, 0)
        )
        # Intra-club game: one game played, one win and one loss across teams.
        self._completed_game(
            self.adults, self.youth, home_score=(7, 0), away_score=(0, 0)
        )
        # A tie counts once for the club team.
        self._completed_game(
            self.adults, self.other_team, home_score=(7, 0), away_score=(0, 7)
        )
        # Draft game must not count.
        draft = GamedayFactory(
            season=self.season,
            league=self.league,
            date=self.today - timedelta(days=2),
            status=Gameday.STATUS_DRAFT,
        )
        draft_game = Gameinfo.objects.create(
            gameday=draft,
            scheduled=time(10, 0),
            field=1,
            officials=self.adults,
            status=Gameinfo.STATUS_COMPLETED,
        )
        draft_game.gameresult_set.create(
            team=self.adults, isHome=True, fh=7, sh=7, pa=0
        )
        draft_game.gameresult_set.create(team=self.other_team, isHome=False)
        # An older-season game must not count in the newest season.
        old_day = GamedayFactory(
            season=self.older_season,
            league=self.league,
            date=self.today - timedelta(days=400),
            status=Gameday.STATUS_PUBLISHED,
        )
        old_game = Gameinfo.objects.create(
            gameday=old_day,
            scheduled=time(10, 0),
            field=1,
            officials=self.adults,
            status=Gameinfo.STATUS_COMPLETED,
        )
        old_game.gameresult_set.create(team=self.adults, isHome=True, fh=7, sh=7, pa=0)
        old_game.gameresult_set.create(team=self.other_team, isHome=False)

        with self.assertNumQueries(14):
            aggregates = self.metrics()["club"]["season_aggregates"]
        assert aggregates["games_played"] == 4
        # own win + SG loss + intra-club win + intra-club loss
        assert aggregates["wins"] == 2
        assert aggregates["losses"] == 2
        assert aggregates["ties"] == 1
        # points scored/conceded per club-team result row
        assert aggregates["points_scored"] == 14 + 0 + 7 + 0 + 7
        assert aggregates["points_conceded"] == 7 + 7 + 0 + 7 + 7

    def test_a_club_without_a_season_returns_no_season_and_zeroes(self):
        empty_club = Club.objects.create(name="Frischer Verein", slug="frischer-verein")
        _team(
            "FV Eins",
            "Frischer Verein Eins",
            club=empty_club,
            category=TeamCategory.ADULTS,
        )

        with self.assertNumQueries(6):
            payload = self.metrics(empty_club)
        club = payload["club"]
        assert club["season"] is None
        assert club["season_aggregates"]["games_played"] == 0
        assert club["season_aggregates"]["wins"] == 0
        assert club["season_aggregates"]["points_scored"] == 0
        rows = {row["key"]: row for row in club["season_aggregates"]["categories"]}
        assert rows["adults"]["teams"] == 1
        assert rows["adults"]["players"] == 0
        assert rows["adults"]["sideline"] == 0

    def test_an_empty_club_renders_zeroed_metrics(self):
        empty_club = Club.objects.create(name="Leerer Verein", slug="leerer-verein")
        with self.assertNumQueries(4):
            payload = self.metrics(empty_club)
        club = payload["club"]
        assert club["season"] is None
        assert club["season_aggregates"]["referees"] == 0
        assert club["season_aggregates"]["games_played"] == 0
        assert club["season_aggregates"]["categories"] == [
            {"key": "adults", "teams": 0, "players": 0, "sideline": 0},
            {"key": "women", "teams": 0, "players": 0, "sideline": 0},
            {"key": "youth", "teams": 0, "players": 0, "sideline": 0},
        ]
        assert club["in_window"]["upcoming_gamedays"] == []
        assert club["in_window"]["live_games"] == 0
        assert club["in_window"]["recent_results"] == 0

    def test_no_personal_data_is_exposed(self):
        PlayerlistFactory(
            team=self.adults,
            season=self.season,
            jersey_number=1,
            player__person__first_name="Fia",
            player__person__last_name="Female",
            player__pass_number=7777777,
        )
        response = self.get({"club": self.club.slug})
        content = response.content.decode()
        assert "Fia" not in content
        assert "Female" not in content
        assert "7777777" not in content


class QueryCountAndEtagTests(ClubMetricsTestBase):
    def test_query_count_is_flat_with_more_clubs_teams_games_and_players(self):
        # A base game on the selected club so both measurements hit the same
        # code path (in-window games, crew positions and compliance).
        base_day = GamedayFactory(
            season=self.season,
            league=self.league,
            date=self.today,
            status=Gameday.STATUS_PUBLISHED,
        )
        base_game = Gameinfo.objects.create(
            gameday=base_day,
            scheduled=time(10, 0),
            field=1,
            officials=self.adults,
            status=Gameinfo.STATUS_COMPLETED,
        )
        base_game.gameresult_set.create(team=self.adults, isHome=True, fh=7, sh=0, pa=0)
        base_game.gameresult_set.create(team=self.other_team, isHome=False)
        PlayerlistFactory(team=self.adults, season=self.season, jersey_number=1)

        # warm the process-wide caches
        self.get({"club": self.club.slug})
        with self.assertNumQueries(EXPECTED_QUERIES):
            self.get({"club": self.club.slug})

        # Add another club with teams, roster rows, games and officials.
        extra_club = Club.objects.create(
            name="Extra Verein", slug="extra-verein", venue_name="Extra Park"
        )
        extra_team = _team(
            "Extra Herren",
            "Extra Verein Herren",
            club=extra_club,
            category=TeamCategory.ADULTS,
        )
        extra_reg = SeasonLeagueTeam.objects.create(
            season=self.season, league=League.objects.create(name="Extra Liga")
        )
        extra_reg.teams.add(extra_team)
        for index in range(5):
            PlayerlistFactory(team=extra_team, season=self.season, jersey_number=index)
            Official.objects.create(
                first_name=f"Extra{index}",
                last_name=f"Ref{index}",
                team=extra_team,
            )
        gameday = GamedayFactory(
            season=self.season,
            league=self.league,
            date=self.today,
            status=Gameday.STATUS_PUBLISHED,
        )
        for index in range(5):
            game = Gameinfo.objects.create(
                gameday=gameday,
                scheduled=time(10 + index, 0),
                field=1,
                officials=self.adults,
                status=Gameinfo.STATUS_COMPLETED,
            )
            game.gameresult_set.create(team=self.adults, isHome=True, fh=7, sh=0, pa=0)
            game.gameresult_set.create(team=self.other_team, isHome=False)

        pin_request_path_caches()
        with self.assertNumQueries(EXPECTED_QUERIES):
            self.get({"club": self.club.slug})

    def test_etag_returns_304_on_match_and_changes_on_club_edit(self):
        first = self.get({"club": self.club.slug})
        assert first.status_code == 200
        etag = first["ETag"]
        revalidated = self.get({"club": self.club.slug}, HTTP_IF_NONE_MATCH=etag)
        assert revalidated.status_code == 304
        assert revalidated["ETag"] == etag

        # A weak validator and a comma-separated list both match.
        weak = self.get({"club": self.club.slug}, HTTP_IF_NONE_MATCH=f"W/{etag}")
        assert weak.status_code == 304
        listed = self.get({"club": self.club.slug}, HTTP_IF_NONE_MATCH=f'"x", {etag}')
        assert listed.status_code == 304

        # A club edit that changes the payload invalidates the cache.
        self.club.name = "Augsburg Centurions Neu"
        self.club.save()

        changed = self.get({"club": self.club.slug}, HTTP_IF_NONE_MATCH=etag)
        assert changed.status_code == 200
        assert changed["ETag"] != etag

    def test_etag_changes_on_team_edit(self):
        etag = self.get({"club": self.club.slug})["ETag"]
        self.adults.category = TeamCategory.WOMEN
        self.adults.save()
        changed = self.get({"club": self.club.slug}, HTTP_IF_NONE_MATCH=etag)
        assert changed.status_code == 200
        assert changed["ETag"] != etag

    def test_etag_changes_on_score_and_status_edit(self):
        gameday = GamedayFactory(
            season=self.season,
            league=self.league,
            date=self.today,
            status=Gameday.STATUS_PUBLISHED,
        )
        game = Gameinfo.objects.create(
            gameday=gameday,
            scheduled=time(10, 0),
            field=1,
            officials=self.adults,
            status=Gameinfo.STATUS_COMPLETED,
        )
        home = game.gameresult_set.create(
            team=self.adults, isHome=True, fh=0, sh=0, pa=0
        )
        game.gameresult_set.create(team=self.other_team, isHome=False)

        with self.assertNumQueries(14):
            etag = self.get({"club": self.club.slug})["ETag"]

        # Score edit on an existing completed result changes the season points.
        home.fh = 7
        home.save()
        after_score = self.get({"club": self.club.slug}, HTTP_IF_NONE_MATCH=etag)
        assert after_score.status_code == 200
        assert after_score["ETag"] != etag

        etag = after_score["ETag"]
        # Status edit on an existing game row moves it out of the results.
        game.status = Gameinfo.STATUS_IN_PROGRESS
        game.save()
        after_status = self.get({"club": self.club.slug}, HTTP_IF_NONE_MATCH=etag)
        assert after_status.status_code == 200
        assert after_status["ETag"] != etag

    def test_etag_changes_with_filter_parameters(self):
        first = self.get({"club": self.club.slug})["ETag"]
        second = self.get({"club": self.other_club.slug})["ETag"]
        assert first != second

"""The player detail page and its statistics (issue #3237).

Service-level tests build the data with factories and read the context dict;
view-level tests go through the real URLs, including the redirects that retire
the old roster-row games list.
"""

from datetime import date
from types import SimpleNamespace

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from django_webtest import WebTest

from gamedays.models import Gameday, Gameinfo, Gameresult, TeamLog, Season
from gamedays.service.team_permission import UserRequestPermission
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    GameresultFactory,
    LeagueFactory,
    PersonFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
    UserFactory,
)
from gameevents.models import GameEvent
from roster.constants import (
    ROSTER_LIST,
    ROSTER_LIST_FOR_SEASON,
    ROSTER_PLAYER_DETAIL,
    ROSTER_PLAYER_DETAIL_SEASON,
    ROSTER_PLAYER_GAMES_LIST,
)
from roster.models import Playerlist, PlayerlistGameday
from roster.service.player_detail_service import (
    PlayerDetailService,
    _row_in_season,
    per_game_lines,
    plain_year,
)
from roster.service.player_event_stats import STAT_FIELDS, PlayerStats
from roster.tests.setup_factories.factories_roster import (
    PlayerFactory,
    PlayerlistFactory,
    PlayerlistGamedayFactory,
)

# Query budgets of the season page: flat in games and seasons. A season
# with v2 events costs one more read than one without (the payload query);
# an empty season skips the game reads entirely.
SEASON_LIST_QUERIES = 3
SEASON_LIST_EMPTY_QUERIES = 2
CURRENT_SEASON_QUERIES = 1
CURRENT_SEASON_FALLBACK_QUERIES = 3
CURRENT_SEASON_NONE_QUERIES = 2

STAFF = UserRequestPermission(is_staff=True)
TEAM_USER = UserRequestPermission(is_user=True)
GUEST = UserRequestPermission()


def log_row(
    game,
    team,
    player=None,
    event="Run",
    value=0,
    sequence=1,
    payload=None,
    source="v2",
    is_deleted=False,
):
    """One projected log row with the scorecard event that wrote it."""
    seq = GameEvent.objects.filter(game=game).count() + 1
    row = TeamLog.objects.create(
        gameinfo=game,
        team=team,
        player=player,
        event=event,
        value=value,
        sequence=sequence,
        half=1,
    )
    if is_deleted:
        TeamLog.objects.filter(pk=row.pk).update(isDeleted=True)
    if source is not None:
        GameEvent.objects.create(
            game=game,
            seq=seq,
            client_id=f"client-{seq}",
            type="play",
            code="code",
            side="home",
            player=player,
            period=1,
            payload=payload or {},
            source=source,
            client_at=timezone.now(),
            team_log=row,
        )
    return row


class PlayerDetailScenario:
    """One player across two seasons, two leagues and a transfer."""

    season = None

    def build(self):
        self.season = SeasonFactory(name="2026")
        self.old_season = SeasonFactory(name="2025")
        self.league = LeagueFactory(name="Landesliga")
        self.second_league = LeagueFactory(name="Bezirksliga")
        self.team = TeamFactory(name="Team A", description="Team A")
        self.other_team = TeamFactory(name="Team B", description="Team B")
        self.opponent = TeamFactory(name="Team C", description="Team C")
        SeasonLeagueTeamFactory(
            season=self.season, league=self.league, teams=[self.team, self.opponent]
        )
        SeasonLeagueTeamFactory(
            season=self.season,
            league=self.second_league,
            teams=[self.other_team, self.opponent],
        )
        SeasonLeagueTeamFactory(
            season=self.old_season, league=self.league, teams=[self.team]
        )
        self.gameday = GamedayFactory(
            season=self.season, league=self.league, date=date(2026, 5, 1)
        )
        self.second_gameday = GamedayFactory(
            season=self.season, league=self.second_league, date=date(2026, 6, 1)
        )
        self.old_gameday = GamedayFactory(
            season=self.old_season, league=self.league, date=date(2025, 5, 1)
        )
        self.game = self.game_on(self.gameday, self.team, self.opponent, 20, 13)
        self.second_game = self.game_on(
            self.second_gameday, self.other_team, self.opponent, 6, 6
        )
        self.old_game = self.game_on(self.old_gameday, self.team, self.opponent, 7, 0)
        self.person = PlayerFactory().person
        self.player = PlayerFactory(person=self.person, pass_number=7777777)
        self.row = PlayerlistFactory(
            team=self.team,
            player=self.player,
            jersey_number=7,
            season=self.season,
            joined_on=date(2026, 1, 1),
            left_on=date(2026, 5, 1),
        )
        self.old_row = PlayerlistFactory(
            team=self.team,
            player=self.player,
            jersey_number=5,
            season=self.old_season,
            joined_on=date(2025, 1, 1),
            left_on=date(2025, 12, 31),
        )
        # A transfer inside the season: one Player, a second team's row.
        self.transfer_row = PlayerlistFactory(
            team=self.other_team,
            player=self.player,
            jersey_number=3,
            season=self.season,
            joined_on=date(2026, 5, 2),
        )
        self.participation = PlayerlistGamedayFactory(
            playerlist=self.row, gameday=self.gameday, gameday_jersey=7
        )
        self.old_participation = PlayerlistGamedayFactory(
            playerlist=self.old_row, gameday=self.old_gameday, gameday_jersey=5
        )
        self.transfer_participation = PlayerlistGamedayFactory(
            playerlist=self.transfer_row,
            gameday=self.second_gameday,
            gameday_jersey=3,
        )
        return self

    @staticmethod
    def game_on(gameday, home, away, home_score, away_score):
        game = GameinfoFactory(gameday=gameday)
        GameresultFactory(
            gameinfo=game, team=home, fh=home_score, sh=0, pa=away_score, isHome=True
        )
        GameresultFactory(gameinfo=game, team=away, fh=away_score, sh=0, pa=home_score)
        return game

    def service(self, permissions=STAFF):
        return PlayerDetailService(self.player, permissions)

    def page(self, season=None, permissions=STAFF):
        return self.service(permissions).page(season or self.season)


class TestPlayerSeasons(TestCase):
    def setUp(self):
        self.data = PlayerDetailScenario().build()

    def test_the_seasons_offer_rows_and_appearances(self):
        with self.assertNumQueries(SEASON_LIST_QUERIES):
            slugs = [season.slug for season in self.data.service().seasons()]
        assert slugs == ["2026", "2025"]

    def test_a_legacy_row_joined_in_a_year_offers_that_year_season(self):
        legacy = PlayerlistFactory(
            team=self.data.team,
            player=self.data.player,
            season=None,
            joined_on=date(2024, 3, 1),
        )
        SeasonFactory(name="2024")

        with self.assertNumQueries(SEASON_LIST_QUERIES):
            slugs = [
                season.slug
                for season in PlayerDetailService(legacy.player, STAFF).seasons()
            ]
        assert "2024" in slugs

    def test_a_player_without_any_row_has_no_seasons(self):
        bare = PlayerFactory()
        with self.assertNumQueries(SEASON_LIST_EMPTY_QUERIES):
            assert PlayerDetailService(bare, STAFF).seasons() == []

    def test_a_legacy_row_in_an_unknown_year_offers_no_season(self):
        other = PlayerFactory()
        PlayerlistFactory(
            team=self.data.team, player=other, season=None, joined_on=date(2019, 1, 1)
        )
        with self.assertNumQueries(SEASON_LIST_QUERIES):
            assert PlayerDetailService(other, STAFF).seasons() == []

    def test_a_missing_season_falls_back_to_the_latest_row_team(self):
        with self.assertNumQueries(1):
            assert self.data.service().team_for_season(None) == self.data.other_team

    def test_the_current_season_is_the_active_rows_season(self):
        with self.assertNumQueries(CURRENT_SEASON_QUERIES):
            assert self.data.service().current_season() == self.data.season

    def test_the_current_season_falls_back_to_the_latest_season(self):
        Playerlist.objects.filter(pk=self.data.transfer_row.pk).update(
            left_on=date(2026, 12, 1)
        )
        with self.assertNumQueries(CURRENT_SEASON_FALLBACK_QUERIES):
            assert self.data.service().current_season() == self.data.season

    def test_the_current_season_is_none_without_any_season(self):
        bare = PlayerFactory()
        with self.assertNumQueries(SEASON_LIST_EMPTY_QUERIES):
            assert PlayerDetailService(bare, STAFF).current_season() is None


class TestPlayerDetailPage(TestCase):
    def setUp(self):
        self.data = PlayerDetailScenario().build()

    def test_the_header_shows_the_active_roster_row_of_the_season(self):
        with self.assertNumQueries(7):
            header = self.data.page()["player"]
        assert header["jersey_number"] == 3
        assert header["first_name"] == self.data.person.first_name
        assert header["last_name"] == self.data.person.last_name
        assert header["pass_number"] == 7777777
        assert header["team_id"] == self.data.other_team.pk

    def test_the_header_counts_the_gamedays_per_league(self):
        with self.assertNumQueries(7):
            header = self.data.page()["player"]
        assert header["gamedays_counter"] == {
            f"{self.data.league.pk}": 1,
            f"{self.data.second_league.pk}": 1,
        }

    def test_a_guest_header_obfuscates_the_name(self):
        with self.assertNumQueries(7):
            header = self.data.page(permissions=GUEST)["player"]
        assert header["first_name"].endswith("****")
        assert header["pass_number"] == 7777777  # the template hides it

    def test_every_appearance_of_the_season_is_listed(self):
        with self.assertNumQueries(7):
            page = self.data.page()
        game_ids = [
            appearance.game.pk
            for group in page["league_groups"]
            for appearance in group["appearances"]
            if appearance.game is not None
        ]
        assert sorted(game_ids) == sorted([self.data.game.pk, self.data.second_game.pk])
        assert page["appearance_count"] == 2

    def test_a_gameday_without_a_game_still_appears(self):
        gameday = GamedayFactory(
            season=self.data.season, league=self.data.league, date=date(2026, 7, 1)
        )
        PlayerlistGamedayFactory(
            playerlist=self.data.row, gameday=gameday, gameday_jersey=7
        )
        with self.assertNumQueries(7):
            page = self.data.page()
        assert page["appearance_count"] == 3
        assert any(
            appearance.game is None
            for group in page["league_groups"]
            for appearance in group["appearances"]
        )

    def test_a_game_without_events_is_listed_and_marked(self):
        with self.assertNumQueries(7):
            page = self.data.page()
        marked = {
            appearance.game.pk: appearance.status
            for group in page["league_groups"]
            for appearance in group["appearances"]
            if appearance.game is not None
        }
        assert marked[self.data.second_game.pk] == "no_events"

    def test_a_game_with_events_is_marked_recorded(self):
        log_row(self.data.game, self.data.team, player=7)
        with self.assertNumQueries(8):
            page = self.data.page()
        marked = {
            appearance.game.pk: appearance.status
            for group in page["league_groups"]
            for appearance in group["appearances"]
            if appearance.game is not None
        }
        assert marked[self.data.game.pk] == "recorded"

    def test_a_v1_game_is_marked_legacy_not_no_events(self):
        # scorecard v1 writes TeamLog rows but no GameEvent
        log_row(self.data.game, self.data.team, player=7, source=None)
        with self.assertNumQueries(8):
            page = self.data.page()
        marked = {
            appearance.game.pk: appearance.status
            for group in page["league_groups"]
            for appearance in group["appearances"]
            if appearance.game is not None
        }
        assert marked[self.data.game.pk] == "legacy"
        assert marked[self.data.second_game.pk] == "no_events"

    def test_appearances_of_another_season_are_not_listed(self):
        with self.assertNumQueries(7):
            page = self.data.page()
        game_ids = [
            appearance.game.pk
            for group in page["league_groups"]
            for appearance in group["appearances"]
            if appearance.game is not None
        ]
        assert self.data.old_game.pk not in game_ids

    def test_a_transfer_shows_both_teams_under_one_player(self):
        with self.assertNumQueries(7):
            page = self.data.page()
        teams = {
            appearance.team.pk
            for group in page["league_groups"]
            for appearance in group["appearances"]
        }
        assert teams == {self.data.team.pk, self.data.other_team.pk}

    def test_the_result_is_read_from_the_teams_gameresult(self):
        with self.assertNumQueries(7):
            page = self.data.page()
        appearance = next(
            appearance
            for group in page["league_groups"]
            for appearance in group["appearances"]
            if appearance.game == self.data.game
        )
        assert (appearance.own_points, appearance.opponent_points) == (20, 13)
        assert appearance.outcome == "win"
        assert appearance.is_home is True

    def test_a_draw_is_reported_as_draw(self):
        with self.assertNumQueries(7):
            page = self.data.page()
        appearance = next(
            appearance
            for group in page["league_groups"]
            for appearance in group["appearances"]
            if appearance.game == self.data.second_game
        )
        assert appearance.outcome == "draw"

    def test_the_league_groups_split_the_appearances(self):
        with self.assertNumQueries(7):
            page = self.data.page()
        names = [group["league"].name for group in page["league_groups"]]
        assert sorted(names) == sorted(
            [self.data.league.name, self.data.second_league.name]
        )

    def test_the_season_statistics_sum_the_attributed_events(self):
        log_row(
            self.data.game,
            self.data.team,
            player=7,
            event="Touchdown",
            value=6,
            payload={"yards": 12},
        )
        log_row(
            self.data.game, self.data.team, player=7, event="Run", payload={"yards": 9}
        )
        with self.assertNumQueries(8):
            summary = self.data.page()["summary"]
        assert (summary.touchdowns, summary.points, summary.rush_yards) == (1, 6, 9)

    def test_events_of_an_older_season_do_not_count(self):
        log_row(
            self.data.old_game,
            self.data.team,
            player=5,
            event="Touchdown",
            value=6,
        )
        with self.assertNumQueries(7):
            assert self.data.page()["summary"].touchdowns == 0

    def test_a_deleted_row_is_not_counted(self):
        log_row(
            self.data.game,
            self.data.team,
            player=7,
            event="Touchdown",
            value=6,
            is_deleted=True,
        )
        with self.assertNumQueries(7):
            assert self.data.page()["summary"].touchdowns == 0

    def test_a_legacy_event_is_not_counted(self):
        log_row(
            self.data.game,
            self.data.team,
            player=7,
            event="Touchdown",
            value=6,
            source="legacy",
        )
        with self.assertNumQueries(8):
            assert self.data.page()["summary"].touchdowns == 0

    def test_an_ambiguous_jersey_is_reported_as_a_quality_note(self):
        twin = PlayerlistFactory(
            team=self.data.team,
            player=PlayerFactory(),
            jersey_number=8,
            season=self.data.season,
        )
        PlayerlistGamedayFactory(
            playerlist=twin, gameday=self.data.gameday, gameday_jersey=7
        )
        log_row(self.data.game, self.data.team, player=7, event="Touchdown", value=6)

        with self.assertNumQueries(8):
            page = self.data.page()
        assert page["summary"].touchdowns == 0
        assert len(page["quality_notes"]) == 1
        note = page["quality_notes"][0]
        assert note["jersey"] == 7
        assert note["team"] == "Team A"
        assert note["count"] == 1

    def test_a_jersey_outside_the_snapshot_is_not_attributed(self):
        log_row(self.data.game, self.data.team, player=99, event="Touchdown", value=6)
        with self.assertNumQueries(8):
            assert self.data.page()["summary"].touchdowns == 0

    def test_the_gameday_jersey_is_used_not_the_season_number(self):
        Playerlist.objects.filter(pk=self.data.row.pk).update(jersey_number=1)
        PlayerlistGameday.objects.filter(pk=self.data.participation.pk).update(
            gameday_jersey=7
        )
        log_row(self.data.game, self.data.team, player=7, event="Touchdown", value=6)
        with self.assertNumQueries(8):
            assert self.data.page()["summary"].touchdowns == 1

    def test_the_summary_counts_how_many_appearances_have_events(self):
        log_row(
            self.data.game, self.data.team, player=7, event="Run", payload={"yards": 1}
        )
        with self.assertNumQueries(8):
            page = self.data.page()
        assert (page["recorded_count"], page["missing_count"]) == (1, 1)

    def test_a_season_without_rows_still_renders_the_latest_header(self):
        empty = SeasonFactory(name="2020")
        with self.assertNumQueries(3):
            page = self.data.page(season=empty)
        assert page["player"]["team_id"] == self.data.other_team.pk
        assert page["appearance_count"] == 0
        # the pill of the shown season is offered even without rows
        assert empty in page["seasons"]
        assert [pill.slug for pill in page["seasons"]] == ["2026", "2025", "2020"]


class TestPlayerDetailQueries(TestCase):
    def setUp(self):
        self.data = PlayerDetailScenario().build()

    def test_the_page_cost_is_pinned(self):
        with self.assertNumQueries(7):
            self.data.service().page(self.data.season)

    def test_the_page_cost_is_flat_in_games_and_seasons(self):
        for _ in range(3):
            game = PlayerDetailScenario.game_on(
                self.data.gameday, self.data.team, self.data.opponent, 1, 0
            )
            log_row(game, self.data.team, player=7, event="Run", payload={"yards": 1})
        extra_season = SeasonFactory(name="2024")
        extra_row = PlayerlistFactory(
            team=self.data.team, player=self.data.player, season=extra_season
        )
        PlayerlistGamedayFactory(
            playerlist=extra_row,
            gameday=GamedayFactory(season=extra_season),
            gameday_jersey=7,
        )
        with self.assertNumQueries(8):
            self.data.service().page(self.data.season)


class TestPlayerDetailEdges(TestCase):
    def setUp(self):
        self.data = PlayerDetailScenario().build()

    # query-assertion-exempt: pure unit test on plain objects, no database access
    def test_plain_year_reads_only_a_four_digit_slug(self):
        assert plain_year("2026") == 2026
        assert plain_year("winter") is None
        assert plain_year("26") is None
        assert plain_year(None) is None

    # query-assertion-exempt: pure unit test on plain objects, no database access
    def test_per_game_lines_lists_every_non_zero_number(self):
        full = PlayerStats(**{name: 1 for name in STAT_FIELDS})
        assert len(per_game_lines(full)) == 18
        assert per_game_lines(PlayerStats()) == []

    # query-assertion-exempt: pure unit test on plain objects, no database access
    def test_a_row_belongs_to_a_season_three_ways(self):
        season = SimpleNamespace(pk=1, slug="2026")
        tagged = SimpleNamespace(season_id=1, pk=10, joined_on=date(2020, 1, 1))
        participated = SimpleNamespace(season_id=2, pk=11, joined_on=date(2020, 1, 1))
        legacy = SimpleNamespace(season_id=None, pk=12, joined_on=date(2026, 3, 1))
        not_joined_yet = SimpleNamespace(
            season_id=None, pk=13, joined_on=date(2019, 3, 1)
        )
        another_season = SimpleNamespace(season_id=3, pk=14, joined_on=date(2026, 3, 1))

        assert _row_in_season(tagged, season, {})
        assert _row_in_season(participated, season, {11: {1}})
        assert _row_in_season(legacy, season, {})
        assert not _row_in_season(not_joined_yet, season, {})
        assert not _row_in_season(another_season, season, {})
        # a slug that is not a year never adopts a legacy row
        assert not _row_in_season(legacy, SimpleNamespace(pk=1, slug="winter"), {})

    def test_a_game_without_scores_has_no_result(self):
        game = GameinfoFactory(gameday=self.data.gameday)
        GameresultFactory(gameinfo=game, team=self.data.team, isHome=True)
        GameresultFactory(gameinfo=game, team=self.data.opponent)
        with self.assertNumQueries(7):
            page = self.data.page()
        appearance = self.appearance(page, game)
        assert appearance.own_points is None
        assert appearance.opponent_points is None
        assert appearance.outcome == ""

    def test_a_loss_is_reported(self):
        game = PlayerDetailScenario.game_on(
            self.data.gameday, self.data.team, self.data.opponent, 0, 7
        )
        with self.assertNumQueries(7):
            page = self.data.page()
        assert self.appearance(page, game).outcome == "loss"

    def test_a_game_result_without_a_team_is_skipped(self):
        Gameresult.objects.create(gameinfo=self.data.second_game, team=None)
        with self.assertNumQueries(7):
            page = self.data.page()
        assert page["quality_notes"] == []
        assert self.appearance(page, self.data.second_game).opponent == (
            self.data.opponent
        )

    def test_a_player_without_rows_renders_without_header(self):
        bare = PlayerFactory()
        with self.assertNumQueries(2):
            page = PlayerDetailService(bare, STAFF).page(self.data.season)
        assert page["player"] is None

    @staticmethod
    def appearance(page, game):
        return next(
            appearance
            for group in page["league_groups"]
            for appearance in group["appearances"]
            if appearance.game == game
        )


class TestDraftGamedays(TestCase):
    """A draft gameday is not public: neither its game link nor its count."""

    def setUp(self):
        self.data = PlayerDetailScenario().build()
        author = UserFactory()
        self.data.gameday.status = Gameday.STATUS_DRAFT
        self.data.gameday.author = author
        self.data.gameday.save()
        self.author = author

    def appearances(self, actor, queries):
        with self.assertNumQueries(queries):
            page = PlayerDetailService(self.data.player, STAFF, actor=actor).page(
                self.data.season
            )
        return page["appearance_count"]

    # query-assertion-exempt: appearances() pins the count of every request
    def test_only_a_reader_of_the_draft_sees_the_appearance(self):
        assert self.appearances(None, 8) == 1
        assert self.appearances(self.author, 9) == 2


class TestPlayerDetailViews(WebTest):
    def setUp(self):
        self.data = PlayerDetailScenario().build()

    def canonical(self, season_slug="2026"):
        return reverse(
            ROSTER_PLAYER_DETAIL_SEASON,
            kwargs={"player_id": self.data.player.pk, "season_slug": season_slug},
        )

    # query-assertion-exempt: the page budget is pinned in TestPlayerDetailQueries;
    # a view count also includes site chrome that varies with test order
    def test_the_canonical_page_renders(self):
        response = self.app.get(self.canonical())
        assert response.status_code == 200
        assert response.context["season"].slug == "2026"
        assert response.context["appearance_count"] == 2
        assert "Team A" in response.text

    # query-assertion-exempt: URL/redirect/visibility behaviour; the page
    # budget is pinned in TestPlayerDetailQueries
    def test_the_bare_player_url_redirects_to_the_current_season(self):
        response = self.app.get(
            reverse(ROSTER_PLAYER_DETAIL, kwargs={"player_id": self.data.player.pk})
        )
        assert response.status_code == 302
        assert response.url == self.canonical()

    # query-assertion-exempt: URL/redirect/visibility behaviour; the page
    # budget is pinned in TestPlayerDetailQueries
    def test_an_unknown_player_404s(self):
        response = self.app.get(
            reverse(ROSTER_PLAYER_DETAIL, kwargs={"player_id": 99999}),
            expect_errors=True,
        )
        assert response.status_code == 404

    # query-assertion-exempt: URL/redirect/visibility behaviour; the page
    # budget is pinned in TestPlayerDetailQueries
    def test_an_unknown_season_slug_404s(self):
        response = self.app.get(self.canonical("1999"), expect_errors=True)
        assert response.status_code == 404

    # query-assertion-exempt: URL/redirect/visibility behaviour; the page
    # budget is pinned in TestPlayerDetailQueries
    def test_a_player_without_any_season_404s(self):
        other = PlayerFactory()
        PlayerlistFactory(
            team=self.data.team,
            player=other,
            season=None,
            joined_on=date(2019, 1, 1),
        )
        response = self.app.get(
            reverse(ROSTER_PLAYER_DETAIL, kwargs={"player_id": other.pk}),
            expect_errors=True,
        )
        assert response.status_code == 404

    # query-assertion-exempt: URL/redirect/visibility behaviour; the page
    # budget is pinned in TestPlayerDetailQueries
    def test_the_old_games_list_redirects_to_the_player_season(self):
        response = self.app.get(
            reverse(ROSTER_PLAYER_GAMES_LIST, kwargs={"pk": self.data.row.pk})
        )
        assert response.status_code == 302
        assert response.url == self.canonical()

    # query-assertion-exempt: URL/redirect/visibility behaviour; the page
    # budget is pinned in TestPlayerDetailQueries
    def test_the_old_games_list_year_redirects_to_that_season(self):
        response = self.app.get(
            reverse(
                ROSTER_PLAYER_GAMES_LIST,
                kwargs={"pk": self.data.row.pk, "year": 2025},
            )
        )
        assert response.status_code == 302
        assert response.url == self.canonical("2025")

    # query-assertion-exempt: URL/redirect/visibility behaviour; the page
    # budget is pinned in TestPlayerDetailQueries
    def test_the_old_games_list_without_a_season_falls_back_to_the_team_roster(self):
        bare = PlayerlistFactory(
            team=self.data.team,
            player=PlayerFactory(),
            season=None,
            joined_on=date(2019, 1, 1),
        )
        response = self.app.get(
            reverse(ROSTER_PLAYER_GAMES_LIST, kwargs={"pk": bare.pk})
        )
        assert response.status_code == 302
        assert (
            response.url
            == f"/club/{self.data.team.club.slug}/team/{self.data.team.pk}/list/"
        )

    # query-assertion-exempt: URL/redirect/visibility behaviour; the page
    # budget is pinned in TestPlayerDetailQueries
    def test_the_old_games_list_year_without_a_season_falls_back_to_the_rows_season(
        self,
    ):
        response = self.app.get(
            reverse(
                ROSTER_PLAYER_GAMES_LIST,
                kwargs={"pk": self.data.row.pk, "year": 1999},
            )
        )
        assert response.status_code == 302
        assert response.url == self.canonical()

    # query-assertion-exempt: URL/redirect/visibility behaviour; the page
    # budget is pinned in TestPlayerDetailQueries
    def test_the_old_games_list_without_a_row_season_uses_the_newest_gameday(self):
        row = PlayerlistFactory(
            team=self.data.team,
            player=self.data.player,
            season=None,
            joined_on=date(2019, 1, 1),
        )
        PlayerlistGamedayFactory(
            playerlist=row, gameday=self.data.old_gameday, gameday_jersey=5
        )
        response = self.app.get(
            reverse(ROSTER_PLAYER_GAMES_LIST, kwargs={"pk": row.pk})
        )
        assert response.status_code == 302
        assert response.url == self.canonical("2025")

    # query-assertion-exempt: URL/redirect/visibility behaviour; the page
    # budget is pinned in TestPlayerDetailQueries
    def test_the_old_games_list_404s_for_a_missing_row(self):
        response = self.app.get(
            reverse(ROSTER_PLAYER_GAMES_LIST, kwargs={"pk": 99999}),
            expect_errors=True,
        )
        assert response.status_code == 404

    # query-assertion-exempt: URL/redirect/visibility behaviour; the page
    # budget is pinned in TestPlayerDetailQueries
    def test_a_guest_sees_no_pass_number_and_no_markers(self):
        response = self.app.get(self.canonical())
        assert "7777777" not in response.text
        assert "roster.player_detail.pass_number" not in response.text

    # query-assertion-exempt: visibility of the fallback name, not a query
    # budget; the page budget is pinned in TestPlayerDetailQueries
    def test_a_guest_sees_an_obfuscated_fallback_name(self):
        bare = PlayerFactory(
            person=PersonFactory(first_name="Geheim", last_name="Nachname")
        )
        response = self.app.get(
            reverse(
                ROSTER_PLAYER_DETAIL_SEASON,
                kwargs={
                    "player_id": bare.pk,
                    "season_slug": self.data.season.slug,
                },
            )
        )
        assert response.status_code == 200
        assert "Geheim" not in response.text
        assert "Nachname" not in response.text
        assert "G****" in response.text
        assert "N****" in response.text

    # query-assertion-exempt: visibility of the pass number, not a query budget;
    # the page budget is pinned in TestPlayerDetailQueries
    def test_a_staff_user_sees_the_pass_number(self):
        self.app.set_user(DBSetup().create_new_user("staff-user", is_staff=True))
        response = self.app.get(self.canonical())
        assert "7777777" in response.text

    # query-assertion-exempt: URL/redirect/visibility behaviour; the page
    # budget is pinned in TestPlayerDetailQueries
    def test_the_roster_list_links_to_the_player_page(self):
        response = self.app.get(
            reverse(
                "club-team-dashboard-season",
                kwargs={
                    "slug": self.data.team.club.slug,
                    "pk": self.data.team.pk,
                    "season_id": self.data.season.pk,
                },
            )
        )
        assert self.canonical() in response.text

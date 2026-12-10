"""Season-scoped rosters (plan Phase 2, §4.3 / §5 / §6).

The roster stops being "the current calendar year" and becomes "a season":
``RosterSeasonService`` answers which seasons a team has and which rows belong
to one, ``PasscheckService.get_roster`` renders one season, the season URL
shows it, and the legacy year URL redirects onto it.
"""

import re
from datetime import date
from http import HTTPStatus

from django.test import TestCase
from django.urls import reverse

from gamedays.models import Season, SeasonLeagueTeam
from gamedays.service.season import current_league_ids, current_season
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import LeagueFactory, TeamFactory
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from passcheck.models import Playerlist
from passcheck.service.roster_season_service import RosterSeasonService
from passcheck.tests.setup_factories.factories_passcheck import PlayerlistFactory
from passcheck.urls import (
    PASSCHECK_PLAYER_HISTORY,
    PASSCHECK_PLAYER_LEAVE,
    PASSCHECK_PLAYER_REACTIVATE,
    PASSCHECK_ROSTER_LIST,
    PASSCHECK_ROSTER_LIST_FOR_SEASON,
    PASSCHECK_ROSTER_LIST_FOR_YEAR,
    PASSCHECK_ROSTER_UPDATE,
)


def _season(name, slug=None):
    season = Season(name=name)
    if slug is not None:
        season.slug = slug
    season.save()
    return season


def _team_in(*seasons, league=None):
    team = TeamFactory(name="Season Team")
    league = league or LeagueFactory(name="Season League")
    for season in seasons:
        SeasonLeagueTeam.objects.create(season=season, league=league).teams.add(team)
    return team, league


class TestSeasonsForTeam(TestCase):
    def test_seasons_are_ordered_by_slug_not_by_name(self):
        # "Zeta" sorts last by name but first by slug; the newer *slug* wins
        # everywhere else in the codebase (gamedays/service/season.py).
        zeta = _season("Zeta Saison 2026", slug="a-saison-2026")
        alpha = _season("Alpha Saison 2025", slug="z-saison-2025")
        team, _ = _team_in(zeta, alpha)

        with self.assertNumQueries(1):
            seasons = list(RosterSeasonService.seasons_for_team(team))

        assert seasons == [alpha, zeta]

    def test_a_team_without_a_season_has_an_empty_selector(self):
        team = TeamFactory(name="Seasonless Team")

        with self.assertNumQueries(1):
            assert list(RosterSeasonService.seasons_for_team(team)) == []

    def test_current_season_is_the_newest_slug_the_team_appears_in(self):
        zeta = _season("Zeta Saison 2026", slug="a-saison-2026")
        alpha = _season("Alpha Saison 2025", slug="z-saison-2025")
        team, _ = _team_in(zeta, alpha)

        with self.assertNumQueries(1):
            assert RosterSeasonService.current_season(team) == alpha

    def test_the_leagues_newer_season_without_a_team_row_is_not_the_teams(self):
        # The divergent-league case: the team's league already registered 2026
        # for another team, the team's own newest row is 2025. ``current_season
        # (team)`` answers the team's own roster scope, end of story.
        mine = _season("Saison 2025", slug="2025")
        newer = _season("Saison 2026", slug="2026")
        team, league = _team_in(mine)
        SeasonLeagueTeam.objects.create(season=newer, league=league).teams.add(
            TeamFactory(name="Other Season Team")
        )

        with self.assertNumQueries(1):
            assert RosterSeasonService.current_season(team) == mine
        assert newer not in list(RosterSeasonService.seasons_for_team(team))

    def test_current_season_is_none_without_a_season_row(self):
        team = TeamFactory(name="Seasonless Team")

        with self.assertNumQueries(1):
            assert RosterSeasonService.current_season(team) is None

    def test_current_season_agrees_with_the_leagues_own_current_season(self):
        # While the team plays in its league's newest season both rules answer
        # the same: ``gamedays.service.season`` stays the delegation seam where
        # it answers the question being asked.
        season = _season("Saison 2026", slug="2026")
        team, league = _team_in(season)

        assert current_league_ids(team) == {league.pk}
        league_current = current_season(league)
        with self.assertNumQueries(1):
            assert RosterSeasonService.current_season(team) == league_current


class TestRosterFor(TestCase):
    def setUp(self):
        self.old = _season("Saison 2025", slug="2025")
        self.new = _season("Saison 2026", slug="2026")
        self.team, _ = _team_in(self.old, self.new)

    def _row(self, name, season=None, joined_on=date(2026, 3, 1), jersey=10):
        return PlayerlistFactory(
            team=self.team,
            jersey_number=jersey,
            joined_on=joined_on,
            season=season,
            player__person__first_name=name,
        )

    def test_the_roster_excludes_other_seasons(self):
        current = self._row("Current", season=self.new)
        past = self._row("Past", season=self.old)

        with self.assertNumQueries(1):
            rows = list(RosterSeasonService.roster_for(self.team, self.new))

        assert rows == [current]
        assert past not in rows

    def test_a_legacy_null_season_row_appears_via_the_year_fallback(self):
        legacy_matching = self._row("LegacyMatch", joined_on=date(2026, 3, 1))
        legacy_other_year = self._row("LegacyOther", joined_on=date(2025, 3, 1))

        with self.assertNumQueries(1):
            rows = list(RosterSeasonService.roster_for(self.team, self.new))

        assert legacy_matching in rows
        assert legacy_other_year not in rows

    def test_a_non_year_slug_has_no_year_fallback(self):
        named = _season("Winterrunde", slug="winterrunde")
        team, _ = _team_in(named)
        legacy = PlayerlistFactory(team=team, joined_on=date(2026, 3, 1))

        with self.assertNumQueries(1):
            assert list(RosterSeasonService.roster_for(team, named)) == []
        assert legacy.season_id is None

    def test_the_row_count_does_not_change_the_query_count(self):
        for index in range(3):
            self._row(f"Few{index}", season=self.new, jersey=index)
        with self.assertNumQueries(1):
            assert len(list(RosterSeasonService.roster_for(self.team, self.new))) == 3
        for index in range(3, 13):
            self._row(f"Many{index}", season=self.new, jersey=index)
        with self.assertNumQueries(1):
            assert len(list(RosterSeasonService.roster_for(self.team, self.new))) == 13


class TestGetRosterForASeason(TestCase):
    def setUp(self):
        pin_request_path_caches()
        self.old = _season("Saison 2025", slug="2025")
        self.new = _season("Saison 2026", slug="2026")
        self.team, _ = _team_in(self.old, self.new)
        self.current = PlayerlistFactory(
            team=self.team,
            jersey_number=4,
            season=self.new,
            joined_on=date(2026, 3, 1),
            player__person__first_name="Current",
        )
        self.past = PlayerlistFactory(
            team=self.team,
            jersey_number=5,
            season=self.old,
            joined_on=date(2025, 3, 1),
            player__person__first_name="Past",
        )
        self.user = DBSetup().create_new_user(self.team.name, is_staff=False)
        self.client.force_login(self.user)

    def _season_url(self, season):
        return reverse(
            PASSCHECK_ROSTER_LIST_FOR_SEASON,
            kwargs={"pk": self.team.pk, "season_id": season.pk},
        )

    def test_the_season_page_shows_only_that_seasons_players(self):
        with self.assertNumQueries(10):
            response = self.client.get(self._season_url(self.new))
        assert response.status_code == HTTPStatus.OK
        content = response.content.decode()
        assert "Current" in content
        assert "Past" not in content

    def test_the_season_selector_offers_every_team_season(self):
        with self.assertNumQueries(10):
            response = self.client.get(self._season_url(self.new))
        content = response.content.decode()
        assert "Saison 2026" in content
        assert "Saison 2025" in content
        assert self._season_url(self.old) in content
        # The active pill is the one linking to the season being shown; a bare
        # "active" in the markup would be satisfied by any unrelated class.
        active = re.search(r'class="nav-link active"[^>]*href="([^"]+)"', content, re.S)
        assert active is not None
        assert active.group(1) == self._season_url(self.new)

    def test_the_query_count_does_not_grow_with_the_roster(self):
        for index in range(2, 14):
            PlayerlistFactory(
                team=self.team,
                jersey_number=index,
                season=self.new,
                joined_on=date(2026, 3, 1),
            )
        with self.assertNumQueries(10):
            response = self.client.get(self._season_url(self.new))
        assert response.status_code == HTTPStatus.OK

    def test_an_unknown_season_is_not_found(self):
        url = reverse(
            PASSCHECK_ROSTER_LIST_FOR_SEASON,
            kwargs={"pk": self.team.pk, "season_id": 9999},
        )
        with self.assertNumQueries(5):
            response = self.client.get(url)
        assert response.status_code == HTTPStatus.NOT_FOUND


class TestRosterListShowsTheCurrentSeason(TestCase):
    def setUp(self):
        pin_request_path_caches()

    def test_the_plain_list_url_shows_the_teams_current_season(self):
        old = _season("Saison 2025", slug="2025")
        new = _season("Saison 2026", slug="2026")
        team, _ = _team_in(old, new)
        current = PlayerlistFactory(
            team=team,
            jersey_number=4,
            season=new,
            joined_on=date(2026, 3, 1),
            player__person__first_name="Current",
        )
        left = PlayerlistFactory(
            team=team,
            jersey_number=6,
            season=new,
            joined_on=date(2026, 3, 1),
            left_on=date(2026, 4, 1),
            left_reason="retired",
            player__person__first_name="Gone",
        )
        PlayerlistFactory(
            team=team,
            jersey_number=5,
            season=old,
            joined_on=date(2025, 3, 1),
            player__person__first_name="Past",
        )
        user = DBSetup().create_new_user(team.name, is_staff=False)
        self.client.force_login(user)

        with self.assertNumQueries(10):
            response = self.client.get(
                reverse(PASSCHECK_ROSTER_LIST, kwargs={"pk": team.pk})
            )

        assert response.status_code == HTTPStatus.OK
        content = response.content.decode()
        assert "Current" in content
        assert "Past" not in content
        assert "Saison 2026" in content
        # The season travels with the action, so leaving/editing/reactivating
        # from this page returns here instead of to the current season.
        for name in (
            PASSCHECK_ROSTER_UPDATE,
            PASSCHECK_PLAYER_LEAVE,
            PASSCHECK_PLAYER_HISTORY,
        ):
            assert (
                f"{reverse(name, kwargs={'pk': current.pk})}?season={new.pk}" in content
            )
        assert re.search(
            rf'action="{reverse(PASSCHECK_PLAYER_REACTIVATE, kwargs={"pk": left.pk})}"'
            rf'[^>]*>.*?name="season" value="{new.pk}"',
            content,
            re.S,
        )


class TestRosterListWithoutASeason(TestCase):
    def setUp(self):
        pin_request_path_caches()

    def test_a_team_without_any_season_falls_back_to_the_calendar_year(self):
        team = TeamFactory(name="Seasonless Team")
        PlayerlistFactory(
            team=team,
            jersey_number=4,
            joined_on=date(date.today().year, 3, 1),
            player__person__first_name="ThisYear",
        )
        # Joined and left before this calendar year: the legacy year filter
        # keeps the row out of today's roster.
        PlayerlistFactory(
            team=team,
            jersey_number=5,
            joined_on=date(date.today().year - 1, 3, 1),
            left_on=date(date.today().year - 1, 12, 31),
            left_reason="retired",
            player__person__first_name="LastYear",
        )
        user = DBSetup().create_new_user(team.name, is_staff=False)
        self.client.force_login(user)

        with self.assertNumQueries(10):
            response = self.client.get(
                reverse(PASSCHECK_ROSTER_LIST, kwargs={"pk": team.pk})
            )

        assert response.status_code == HTTPStatus.OK
        content = response.content.decode()
        assert "ThisYear" in content
        assert "LastYear" not in content
        assert "/list/season/" not in content
        assert f"Ligajahr {date.today().year}" in content


class TestTheTeamSeasonIsTheSameOnEveryUrl(TestCase):
    """One rule for "the team's current season", on every roster URL.

    The team's league already registered 2026 for another team; the team's own
    newest row is 2025. ``/list/`` and the bookmarked legacy year URL must both
    answer 2025, or the two URLs disagree about the same team.
    """

    def setUp(self):
        pin_request_path_caches()
        self.mine = _season("Saison 2025", slug="2025")
        self.newer = _season("Saison 2026", slug="2026")
        self.team, self.league = _team_in(self.mine)
        SeasonLeagueTeam.objects.create(
            season=self.newer, league=self.league
        ).teams.add(TeamFactory(name="Other Season Team"))
        PlayerlistFactory(
            team=self.team,
            jersey_number=4,
            season=self.mine,
            joined_on=date(2025, 3, 1),
            player__person__first_name="Mine",
        )
        user = DBSetup().create_new_user(self.team.name, is_staff=False)
        self.client.force_login(user)

    def _season_url(self, season):
        return reverse(
            PASSCHECK_ROSTER_LIST_FOR_SEASON,
            kwargs={"pk": self.team.pk, "season_id": season.pk},
        )

    def test_the_plain_list_url_shows_the_teams_own_newest_season(self):
        with self.assertNumQueries(10):
            response = self.client.get(
                reverse(PASSCHECK_ROSTER_LIST, kwargs={"pk": self.team.pk})
            )

        assert response.status_code == HTTPStatus.OK
        content = response.content.decode()
        assert "Mine" in content
        active = re.search(r'class="nav-link active"[^>]*href="([^"]+)"', content, re.S)
        assert active is not None
        assert active.group(1) == self._season_url(self.mine)

    def test_a_bookmarked_year_url_redirects_to_the_same_season(self):
        with self.assertNumQueries(3):
            response = self.client.get(
                reverse(
                    PASSCHECK_ROSTER_LIST_FOR_YEAR,
                    kwargs={"pk": self.team.pk, "season": 2019},
                )
            )

        assert response.status_code == HTTPStatus.FOUND
        assert response.url == self._season_url(self.mine)


class TestLegacyYearUrlRedirects(TestCase):
    def setUp(self):
        pin_request_path_caches()

    def _year_url(self, team, year):
        return reverse(
            PASSCHECK_ROSTER_LIST_FOR_YEAR, kwargs={"pk": team.pk, "season": year}
        )

    def _season_url(self, team, season):
        return reverse(
            PASSCHECK_ROSTER_LIST_FOR_SEASON,
            kwargs={"pk": team.pk, "season_id": season.pk},
        )

    def test_a_year_redirects_to_the_season_with_that_slug(self):
        season = _season("Saison 2026", slug="2026")
        team, _ = _team_in(season)

        with self.assertNumQueries(2):
            response = self.client.get(self._year_url(team, 2026))

        assert response.status_code == HTTPStatus.FOUND
        assert response.url == self._season_url(team, season)

    def test_an_unmatched_year_redirects_to_the_teams_current_season(self):
        old = _season("Saison 2025", slug="2025")
        new = _season("Saison 2026", slug="2026")
        team, _ = _team_in(old, new)

        with self.assertNumQueries(3):
            response = self.client.get(self._year_url(team, 2019))

        assert response.status_code == HTTPStatus.FOUND
        assert response.url == self._season_url(team, new)

    def test_a_valid_team_without_any_season_never_404s(self):
        team = TeamFactory(name="Seasonless Team")

        with self.assertNumQueries(3):
            response = self.client.get(self._year_url(team, 2026))

        assert response.status_code == HTTPStatus.FOUND
        assert response.url == reverse(PASSCHECK_ROSTER_LIST, kwargs={"pk": team.pk})

    def test_an_unknown_team_is_not_found(self):
        url = reverse(
            PASSCHECK_ROSTER_LIST_FOR_YEAR, kwargs={"pk": 987654, "season": 2026}
        )
        with self.assertNumQueries(2):
            response = self.client.get(url)

        assert response.status_code == HTTPStatus.NOT_FOUND

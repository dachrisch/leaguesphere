"""The team's gamedays page reached from the navigation "Spieltage" entry."""

from http import HTTPStatus

from django.test import TestCase, override_settings
from django.urls import reverse

from gamedays.models import Gameinfo, Gameday
from gamedays.tests.setup_factories.factories import (
    ClubFactory,
    GamedayFactory,
    GameresultFactory,
    GameinfoFactory,
    LeagueFactory,
    SeasonFactory,
    SeasonLeagueTeamFactory,
    TeamFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from roster.constants import (
    ROSTER_TEAM_GAMEDAYS,
    ROSTER_TEAM_GAMEDAYS_FOR_SEASON,
)


class TeamGamedaysViewTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.club = ClubFactory(name="Gameday Verein")
        cls.team = TeamFactory(
            name="GV Eins", description="Gameday Verein Eins", club=cls.club
        )
        cls.opponent = TeamFactory(
            name="GV Zwei", description="Gameday Verein Zwei", club=cls.club
        )
        cls.league = LeagueFactory(name="Test Liga")
        cls.season = SeasonFactory(name="2030")
        cls.old_season = SeasonFactory(name="2029")
        cls.season.slug = "2030"
        cls.season.save()
        cls.old_season.slug = "2029"
        cls.old_season.save()
        SeasonLeagueTeamFactory(season=cls.season, league=cls.league, teams=[cls.team])
        SeasonLeagueTeamFactory(
            season=cls.old_season, league=cls.league, teams=[cls.team]
        )
        cls.gameday = GamedayFactory(
            name="Spieltag Eins",
            season=cls.season,
            league=cls.league,
            date="2030-05-01",
            status=Gameday.STATUS_PUBLISHED,
        )
        cls.old_gameday = GamedayFactory(
            name="Alter Spieltag",
            season=cls.old_season,
            league=cls.league,
            date="2029-05-01",
            status=Gameday.STATUS_PUBLISHED,
        )
        cls.game = GameinfoFactory(
            gameday=cls.gameday,
            scheduled="10:00",
            field=1,
            officials=cls.team,
            status=Gameinfo.STATUS_COMPLETED,
            stage="Gruppe",
        )
        GameresultFactory(gameinfo=cls.game, team=cls.team, fh=7, sh=6, isHome=True)
        GameresultFactory(
            gameinfo=cls.game, team=cls.opponent, fh=0, sh=0, isHome=False
        )
        cls.old_game = GameinfoFactory(
            gameday=cls.old_gameday,
            scheduled="10:00",
            field=1,
            officials=cls.team,
            status=Gameinfo.STATUS_COMPLETED,
            stage="Gruppe",
        )
        GameresultFactory(gameinfo=cls.old_game, team=cls.team, fh=3, sh=0, isHome=True)

    def test_current_season_lists_the_team_games(self):
        url = reverse(ROSTER_TEAM_GAMEDAYS, kwargs={"pk": self.team.pk})
        self.client.get(url)  # warm the process-wide caches
        pin_request_path_caches()
        with self.assertNumQueries(7):
            response = self.client.get(url)

        assert response.status_code == HTTPStatus.OK
        groups = response.context["league_groups"]
        assert len(groups) == 1
        assert groups[0]["league_name"] == "Test Liga"
        games = groups[0]["games"]
        assert len(games) == 1
        assert games[0]["gameday_name"] == "Spieltag Eins"
        assert games[0]["opponent"] == "Gameday Verein Zwei"
        expected_opponent_url = reverse(
            ROSTER_TEAM_GAMEDAYS_FOR_SEASON,
            kwargs={"pk": self.opponent.pk, "season_id": self.season.pk},
        )
        assert games[0]["opponent_url"] == expected_opponent_url
        assert games[0]["opponent_id"] == self.opponent.pk
        assert games[0]["home_score"] == 13
        assert games[0]["away_score"] == 0
        assert games[0]["own_score"] == 13
        assert games[0]["opponent_score"] == 0
        assert games[0]["outcome"] == "win"
        content = response.content.decode()
        assert "Spieltag Eins" in content
        assert expected_opponent_url in content
        assert "Sieg" in content
        assert "Zurück zum Team" in content
        assert "Zurück zum Roster" not in content

    @override_settings(SITEMAP_DOMAIN="example.com")
    def test_page_offers_the_team_calendar_subscription(self):
        url = reverse(ROSTER_TEAM_GAMEDAYS, kwargs={"pk": self.team.pk})
        self.client.get(url)  # warm the process-wide caches
        pin_request_path_caches()
        with self.assertNumQueries(7):
            response = self.client.get(url)

        feed = f"/liveticker/calendar/team/{self.team.pk}.ics"
        self.assertContains(response, f'href="webcal://example.com{feed}"')
        self.assertContains(response, f'data-calendar-url="https://example.com{feed}"')
        self.assertContains(response, "Kalender")

    def test_page_renders_in_english(self):
        url = reverse(ROSTER_TEAM_GAMEDAYS, kwargs={"pk": self.team.pk})
        self.client.get(url)  # warm the process-wide caches
        pin_request_path_caches()
        with self.assertNumQueries(7):
            response = self.client.get(url, HTTP_ACCEPT_LANGUAGE="en")

        assert response.status_code == HTTPStatus.OK
        content = response.content.decode()
        assert "Gamedays Gameday Verein Eins" in content
        assert "Back to team" in content
        assert "Zurück zum Team" not in content
        assert "Season" in content
        assert "Opponent" in content
        assert "Win" in content

    def test_loss_draw_and_missing_opponent_results(self):
        loss_game = GameinfoFactory(
            gameday=self.gameday,
            scheduled="11:00",
            field=2,
            officials=self.team,
            status=Gameinfo.STATUS_COMPLETED,
            stage="Gruppe",
        )
        GameresultFactory(gameinfo=loss_game, team=self.team, fh=0, sh=0, isHome=True)
        GameresultFactory(
            gameinfo=loss_game, team=self.opponent, fh=7, sh=0, isHome=False
        )
        draw_game = GameinfoFactory(
            gameday=self.gameday,
            scheduled="12:00",
            field=3,
            officials=self.team,
            status=Gameinfo.STATUS_COMPLETED,
            stage="Gruppe",
        )
        GameresultFactory(gameinfo=draw_game, team=self.team, fh=6, sh=0, isHome=False)
        GameresultFactory(
            gameinfo=draw_game, team=self.opponent, fh=6, sh=0, isHome=True
        )
        # Opponent slot exists but has no team (placeholder) and lone result uses pa.
        placeholder_game = GameinfoFactory(
            gameday=self.gameday,
            scheduled="13:00",
            field=1,
            officials=self.team,
            status=Gameinfo.STATUS_COMPLETED,
            stage="Gruppe",
        )
        GameresultFactory(
            gameinfo=placeholder_game, team=self.team, fh=2, sh=0, isHome=True
        )
        GameresultFactory(
            gameinfo=placeholder_game, team=None, fh=0, sh=0, isHome=False
        )
        lone_game = GameinfoFactory(
            gameday=self.gameday,
            scheduled="14:00",
            field=2,
            officials=self.team,
            status=Gameinfo.STATUS_COMPLETED,
            stage="Gruppe",
        )
        GameresultFactory(
            gameinfo=lone_game, team=self.team, fh=1, sh=0, isHome=True, pa=5
        )
        # Same team on both sides never counts as its own opponent.
        own_both_game = GameinfoFactory(
            gameday=self.gameday,
            scheduled="15:00",
            field=3,
            officials=self.team,
            status=Gameinfo.STATUS_COMPLETED,
            stage="Gruppe",
        )
        GameresultFactory(
            gameinfo=own_both_game, team=self.team, fh=4, sh=0, isHome=True
        )
        GameresultFactory(
            gameinfo=own_both_game, team=self.team, fh=0, sh=0, isHome=False
        )

        url = reverse(ROSTER_TEAM_GAMEDAYS, kwargs={"pk": self.team.pk})
        self.client.get(url)
        with self.assertNumQueries(7):
            response = self.client.get(url)
        games = {
            game["scheduled"].strftime("%H:%M"): game
            for game in response.context["league_groups"][0]["games"]
        }
        assert games["11:00"]["outcome"] == "loss"
        assert games["11:00"]["own_score"] == 0
        assert games["11:00"]["opponent_score"] == 7
        assert games["11:00"]["opponent_url"] == reverse(
            ROSTER_TEAM_GAMEDAYS_FOR_SEASON,
            kwargs={"pk": self.opponent.pk, "season_id": self.season.pk},
        )
        assert games["12:00"]["outcome"] == "draw"
        assert games["12:00"]["own_score"] == 6
        assert games["12:00"]["opponent_score"] == 6
        assert games["12:00"]["is_home"] is False
        assert games["13:00"]["opponent"] == "—"
        assert games["13:00"]["opponent_url"] == ""
        assert games["13:00"]["opponent_score"] == 0
        assert games["14:00"]["opponent"] == "—"
        assert games["14:00"]["opponent_url"] == ""
        assert games["14:00"]["opponent_score"] == 5
        assert games["15:00"]["opponent"] == "—"
        assert games["15:00"]["opponent_score"] == 0
        content = response.content.decode()
        assert "Niederlage" in content
        assert "Unentschieden" in content

    def test_a_team_without_a_season_has_no_league_groups(self):
        team = TeamFactory(
            name="GV Ohne Saison", description="Gameday Verein Ohne Saison"
        )
        url = reverse(ROSTER_TEAM_GAMEDAYS, kwargs={"pk": team.pk})
        self.client.get(url)
        with self.assertNumQueries(5):
            response = self.client.get(url)

        assert response.status_code == HTTPStatus.OK
        assert response.context["season"] is None
        assert response.context["league_groups"] == []

    def test_a_season_without_results_has_no_league_groups(self):
        url = reverse(
            ROSTER_TEAM_GAMEDAYS_FOR_SEASON,
            kwargs={"pk": self.opponent.pk, "season_id": self.old_season.pk},
        )
        self.client.get(url)
        with self.assertNumQueries(7):
            response = self.client.get(url)

        assert response.status_code == HTTPStatus.OK
        assert response.context["league_groups"] == []

    def test_explicit_old_season_lists_its_game(self):
        url = reverse(
            ROSTER_TEAM_GAMEDAYS_FOR_SEASON,
            kwargs={"pk": self.team.pk, "season_id": self.old_season.pk},
        )
        self.client.get(url)  # warm the process-wide caches
        pin_request_path_caches()
        with self.assertNumQueries(8):
            response = self.client.get(url)

        assert response.status_code == HTTPStatus.OK
        games = response.context["league_groups"][0]["games"]
        assert games[0]["gameday_name"] == "Alter Spieltag"
        assert games[0]["opponent_url"] == ""
        assert response.context["season"] == self.old_season

    def test_unknown_team_is_404(self):
        with self.assertNumQueries(3):
            response = self.client.get(
                reverse(ROSTER_TEAM_GAMEDAYS, kwargs={"pk": 999999})
            )
        assert response.status_code == HTTPStatus.NOT_FOUND

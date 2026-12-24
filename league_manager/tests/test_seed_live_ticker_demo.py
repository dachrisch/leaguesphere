"""Seed command for a live ticker game (club page cards + v2 ticker)."""

from datetime import date
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.urls import reverse

from gamedays.models import (
    Club,
    Gameday,
    Gameresult,
    Gameinfo,
    League,
    Season,
    Team,
    TeamLog,
)
from gamedays.tests.setup_factories.factories import ClubFactory, TeamFactory
from league_manager.management.commands.seed_live_ticker_demo import (
    DEMO_AWAY_NAME,
    DEMO_CLUB_NAME,
    DEMO_HOME_NAME,
    DEMO_LEAGUE,
    DEMO_SEASON,
)


class SeedLiveTickerDemoTest(TestCase):
    def _seed(self, **options):
        out = StringIO()
        options.setdefault("stdout", out)
        call_command("seed_live_ticker_demo", **options)
        return out.getvalue()

    # query-assertion-exempt: management command seed outcome
    def test_seeds_a_today_live_game_with_scores_ticks_and_urls(self):
        day = date(2026, 12, 23)
        output = self._seed(date=day)

        club = Club.objects.get(name=DEMO_CLUB_NAME)
        home = Team.objects.get(name=DEMO_HOME_NAME)
        away = Team.objects.get(name=DEMO_AWAY_NAME)
        assert home.club == club
        assert away.club == club
        gameday = Gameday.objects.get(
            name="Liveticker Demo Spieltag",
            date=day,
            season__name=DEMO_SEASON,
            league__name=DEMO_LEAGUE,
        )
        assert gameday.status == Gameday.STATUS_PUBLISHED
        game = Gameinfo.objects.get(gameday=gameday, stage="Liveticker Demo Spiel")
        assert game.status == "1. Halbzeit"
        results = {row.team_id: row for row in Gameresult.objects.filter(gameinfo=game)}
        assert (results[home.pk].fh, results[home.pk].sh) == (8, 6)
        assert results[home.pk].isHome is True
        assert (results[away.pk].fh, results[away.pk].sh) == (7, 0)
        assert results[away.pk].isHome is False
        assert TeamLog.objects.filter(gameinfo=game).count() == 3
        assert (
            reverse(
                "liveticker-v2-game",
                kwargs={"gameday_id": gameday.pk, "game_id": game.pk},
            )
            in output
        )
        assert reverse("club-detail", kwargs={"slug": club.slug}) in output

    # query-assertion-exempt: management command idempotence outcome
    def test_is_idempotent_for_the_same_date(self):
        day = date(2026, 12, 23)
        self._seed(date=day)
        counts = (
            Club.objects.count(),
            Team.objects.count(),
            League.objects.count(),
            Season.objects.count(),
            Gameday.objects.count(),
            Gameinfo.objects.count(),
            Gameresult.objects.count(),
            TeamLog.objects.count(),
        )

        self._seed(date=day)

        assert counts == (
            Club.objects.count(),
            Team.objects.count(),
            League.objects.count(),
            Season.objects.count(),
            Gameday.objects.count(),
            Gameinfo.objects.count(),
            Gameresult.objects.count(),
            TeamLog.objects.count(),
        )

    # query-assertion-exempt: management command seed outcome
    def test_club_option_uses_the_clubs_first_two_teams(self):
        club = ClubFactory(name="Live Verein")
        home = TeamFactory(name="Live Eins", description="Live Eins", club=club)
        away = TeamFactory(name="Live Zwei", description="Live Zwei", club=club)
        day = date(2026, 12, 23)

        output = self._seed(club=club.slug, date=day)

        assert not Club.objects.filter(name=DEMO_CLUB_NAME).exists()
        gameday = Gameday.objects.get(name="Liveticker Test Live Verein", date=day)
        game = Gameinfo.objects.get(gameday=gameday, stage="Liveticker Demo Spiel")
        assert set(
            Gameresult.objects.filter(gameinfo=game).values_list("team_id", flat=True)
        ) == {home.pk, away.pk}
        assert reverse("club-detail", kwargs={"slug": club.slug}) in output

    # query-assertion-exempt: management command error outcome
    def test_unknown_club_and_too_few_teams_raise_command_error(self):
        with self.assertRaises(CommandError):
            self._seed(club="does-not-exist")

        club = ClubFactory(name="Einzel Verein")
        TeamFactory(name="Einzel Team", description="Einzel Team", club=club)
        with self.assertRaises(CommandError):
            self._seed(club=club.slug)

    # query-assertion-exempt: management command association backfill outcome
    def test_existing_demo_club_and_team_without_association_get_one(self):
        club = ClubFactory(name=DEMO_CLUB_NAME, association=None)
        TeamFactory(
            name=DEMO_HOME_NAME,
            description=DEMO_HOME_NAME,
            location="Demo",
            club=club,
            association=None,
        )
        day = date(2026, 12, 23)

        self._seed(date=day)

        club.refresh_from_db()
        team = Team.objects.get(name=DEMO_HOME_NAME)
        assert club.association is not None
        assert team.association_id == club.association_id

"""Seed one live game for testing the liveticker and club live cards.

Run it on a local/dev/stage database; it is idempotent for the same date::

    python manage.py seed_live_ticker_demo
    python manage.py seed_live_ticker_demo --club munich-spatzen

With ``--club`` the two teams of that Verein play the seeded live game, so the
club profile's live-score cards show the game too. Without it a namespaced
demo Verein and two demo teams are created. The gameday is dated today so the
v2 liveticker home discovers it, and the game carries a live status, scores
and a few tick events.
"""

from datetime import date, time

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.urls import reverse
from django.utils import timezone

from gameevents.service.vocabulary import PASS, PAT1, TOUCHDOWN
from gamedays.constants import LEAGUE_GAMEDAY_DETAIL
from gamedays.models import (
    Association,
    Club,
    Gameday,
    Gameresult,
    Gameinfo,
    League,
    Season,
    Team,
    TeamLog,
)
from gamedays.service.club_metrics import club_team_queryset
from liveticker.constants import LIVETICKER_V2_GAMEDAY, LIVETICKER_V2_GAME
from liveticker.service.liveticker_service import LIVE_STATUSES

DEMO_CLUB_NAME = "Liveticker Demo Verein"
DEMO_HOME_NAME = "Liveticker Demo Heim"
DEMO_AWAY_NAME = "Liveticker Demo Gast"
DEMO_LEAGUE = "Liveticker Demo Liga"
DEMO_SEASON = "Liveticker Demo Saison"
DEMO_GAMEDAY = "Liveticker Demo Spieltag"
DEMO_STAGE = "Liveticker Demo Spiel"
DEMO_USERNAME = "liveticker-demo"


class Command(BaseCommand):
    help = "Seed a live game for the liveticker (default: today, demo teams)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--club",
            default=None,
            help="Existing club slug whose first two teams play the live game.",
        )
        parser.add_argument(
            "--date",
            type=date.fromisoformat,
            default=None,
            help="Gameday date (YYYY-MM-DD). Defaults to today.",
        )
        parser.add_argument(
            "--status",
            default=LIVE_STATUSES[0],
            help="Gameinfo live status (default: 1. Halbzeit).",
        )
        parser.add_argument(
            "--author-username",
            default=None,
            help="Existing user used as tick/gameday author (default: liveticker-demo).",
        )

    def handle(self, *args, **options):
        gameday_date = options["date"] or timezone.localdate()
        status = options["status"] or LIVE_STATUSES[0]
        if options["club"]:
            club, teams = self._club_teams(options["club"])
        else:
            club, teams = self._demo_teams()
        home, away = teams

        author_username = options.get("author_username") or DEMO_USERNAME
        user, _ = User.objects.get_or_create(
            username=author_username,
            defaults={"is_staff": True, "email": "liveticker-demo@demo.local"},
        )
        league, _ = League.objects.get_or_create(name=DEMO_LEAGUE)
        season, _ = Season.objects.get_or_create(name=DEMO_SEASON)
        gameday_name = (
            DEMO_GAMEDAY if options["club"] is None else f"Liveticker Test {club.name}"
        )
        gameday, _ = Gameday.objects.update_or_create(
            name=gameday_name,
            date=gameday_date,
            season=season,
            league=league,
            defaults={
                "start": time(13, 30),
                "format": "6_2",
                "address": "Liveticker Testfeld",
                "status": Gameday.STATUS_PUBLISHED,
                "author": user,
                "published_at": timezone.now(),
            },
        )

        game, _ = Gameinfo.objects.update_or_create(
            gameday=gameday,
            stage=DEMO_STAGE,
            defaults={
                "scheduled": time(13, 30),
                "field": 1,
                "status": status,
                "standing": "Liveticker",
                "stage_category": "preliminary",
                "officials": home,
                "gameStarted": time(13, 30),
                "gameHalftime": None,
                "gameFinished": None,
                "in_possession": None,
            },
        )
        Gameresult.objects.update_or_create(
            gameinfo=game,
            team=home,
            defaults={"isHome": True, "fh": 8, "sh": 6, "pa": 0},
        )
        Gameresult.objects.update_or_create(
            gameinfo=game,
            team=away,
            defaults={"isHome": False, "fh": 7, "sh": 0, "pa": 0},
        )
        self._ticks(game, home, away, user)

        game_url = reverse(
            LIVETICKER_V2_GAME,
            kwargs={"gameday_id": gameday.pk, "game_id": game.pk},
        )
        gameday_url = reverse(LIVETICKER_V2_GAMEDAY, kwargs={"gameday_id": gameday.pk})
        club_url = reverse("club-detail", kwargs={"slug": club.slug})
        self.stdout.write(
            self.style.SUCCESS(
                f"Liveticker demo seeded: gameday {gameday.pk} on {gameday_date}, "
                f"game {game.pk} ({status}) {home.description} vs {away.description}."
            )
        )
        self.stdout.write(f"  Ticker: {gameday_url}")
        self.stdout.write(f"  Game:   {game_url}")
        self.stdout.write(f"  Club:   {club_url}")
        self.stdout.write(
            f"  Gameday detail: {reverse(LEAGUE_GAMEDAY_DETAIL, kwargs={'pk': gameday.pk})}"
        )

    def _club_teams(self, slug):
        club = Club.objects.filter(slug=slug).first()
        if club is None:
            raise CommandError(f"Unknown club slug: {slug}")
        teams = list(club_team_queryset(club))[:2]
        if len(teams) < 2:
            raise CommandError(f"Club {slug} needs at least two teams for a live game")
        return club, teams

    def _demo_teams(self):
        association, _ = Association.objects.get_or_create(
            abbr="DEMO", name="Demo Verband"
        )
        club, _ = Club.objects.get_or_create(
            name=DEMO_CLUB_NAME, defaults={"association": association}
        )
        if club.association_id is None:
            club.association = association
            club.save(update_fields=["association"])
        teams = []
        for name in (DEMO_HOME_NAME, DEMO_AWAY_NAME):
            team, _ = Team.objects.get_or_create(
                name=name,
                defaults={
                    "description": name,
                    "location": "Demo",
                    "club": club,
                    "association": association,
                },
            )
            if team.association_id is None:
                team.association = association
                team.save(update_fields=["association"])
            teams.append(team)
        return club, teams

    def _ticks(self, game, home, away, user):
        TeamLog.objects.filter(gameinfo=game).delete()
        TeamLog.objects.create(
            gameinfo=game,
            team=home,
            sequence=1,
            player=7,
            event=TOUCHDOWN,
            value=6,
            half=1,
            author=user,
        )
        TeamLog.objects.create(
            gameinfo=game,
            team=home,
            sequence=2,
            player=7,
            event=PAT1,
            value=1,
            half=1,
            author=user,
        )
        TeamLog.objects.create(
            gameinfo=game,
            team=away,
            sequence=3,
            player=12,
            event=PASS,
            input="25 Yards",
            value=0,
            half=1,
            author=user,
        )

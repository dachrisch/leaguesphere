"""A small league world for kernel tests: two leagues, three teams, two games."""

import datetime

from django.contrib.auth.models import User
from django.utils import timezone

from access.models import SYSTEM, Grant
from core.authz import Actor
from gamedays.models import (
    Association,
    Club,
    Gameday,
    Gameinfo,
    Gameresult,
    League,
    Season,
    SeasonLeagueTeam,
    Team,
)
from officials.models import (
    Official,
    OfficialGamedaySignup,
    OfficialLicense,
    OfficialLicenseHistory,
)


class World:
    """League A holds X and Y, league B holds Z. g1 is officiated by X, g2 by Y."""

    def __init__(self):
        self.season = Season.objects.create(name="2030")
        self.association = Association.objects.create(
            abbr="WA", name="World Association"
        )
        self.association2 = Association.objects.create(
            abbr="WB", name="World Association Two"
        )
        self.a = League.objects.create(name="A")
        self.b = League.objects.create(name="B")
        mk = lambda n: Team.objects.create(name=n, description=n, location="x")
        self.x, self.y, self.z = mk("X"), mk("Y"), mk("Z")
        self.club_a = Club.objects.create(name="World Club A")
        self.club_b = Club.objects.create(name="World Club B")
        Team.objects.filter(pk__in=(self.x.pk, self.y.pk)).update(club=self.club_a)
        Team.objects.filter(pk=self.z.pk).update(club=self.club_b)
        self.x.club = self.club_a
        self.y.club = self.club_a
        self.z.club = self.club_b
        for league, teams in ((self.a, (self.x, self.y)), (self.b, (self.z,))):
            row = SeasonLeagueTeam.objects.create(season=self.season, league=league)
            row.teams.add(*teams)
        self.author = User.objects.create_user("author")
        self.date = datetime.date(2030, 5, 4)
        self.gd = self.gameday(self.a, Gameday.STATUS_PUBLISHED)
        self.draft = self.gameday(self.a, Gameday.STATUS_DRAFT)
        self.other_gd = self.gameday(self.a, Gameday.STATUS_PUBLISHED)
        self.gd_b = self.gameday(self.b, Gameday.STATUS_PUBLISHED)
        self.g1 = self.game(self.gd, officials=self.x, plays=(self.y, self.z))
        self.g2 = self.game(self.gd, officials=self.y, plays=(self.x, self.z))
        self.g_other = self.game(
            self.other_gd, officials=self.x, plays=(self.y, self.z)
        )
        self.g_b = self.game(self.gd_b, officials=self.z, plays=(self.x, self.y))
        self.official = Official.objects.create(
            first_name="R", last_name="Ef", team=self.z
        )
        # the platform rollout rows come from a data migration, which a
        # TransactionTestCase elsewhere in the shard may have truncated
        from access.service.rollout import seed_rows

        seed_rows()

    def gameday(self, league, status):
        return Gameday.objects.create(
            name="gd",
            season=self.season,
            league=league,
            date=self.date,
            start=datetime.time(10),
            author=self.author,
            status=status,
        )

    def game(self, gameday, officials, plays):
        game = Gameinfo.objects.create(
            gameday=gameday, scheduled=datetime.time(10), field=1, officials=officials
        )
        for team in plays:
            Gameresult.objects.create(gameinfo=game, team=team, isHome=team is plays[0])
        return Gameinfo.objects.select_related("gameday").get(pk=game.pk)

    def licence(self, name="F2", days_before=30):
        """A licence of the world's official, obtained ``days_before`` the gameday."""
        return OfficialLicenseHistory.objects.create(
            official=self.official,
            license=OfficialLicense.objects.get_or_create(name=name)[0],
            created_at=self.date - datetime.timedelta(days=days_before),
        )

    def finish(self, game):
        """Mark the game ``beendet`` and return it as the kernel sees it."""
        Gameinfo.objects.filter(pk=game.pk).update(status=Gameinfo.STATUS_COMPLETED)
        return Gameinfo.objects.select_related("gameday").get(pk=game.pk)

    def signup(self, gameday, on_time=True, licensed=True):
        if licensed:
            self.licence()
        row = OfficialGamedaySignup.objects.create(
            gameday=gameday, official=self.official
        )
        day = self.date if on_time else self.date + datetime.timedelta(days=1)
        stamp = timezone.make_aware(datetime.datetime.combine(day, datetime.time(9)))
        OfficialGamedaySignup.objects.filter(pk=row.pk).update(created_at=stamp)
        return row

    def user_with(self, name, **grant):
        user = User.objects.create_user(name)
        Grant.objects.grant(user, **grant, by=SYSTEM)
        return Actor(user=user)

    def fresh(self, actor):
        """The same actor with an empty cache (a new request)."""
        return Actor(user=actor.user, official_id=actor.official_id)

"""Journey progress and club metrics carry fan-facing display names (#3267)."""

from datetime import time, timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from django.utils.translation import override
from rest_framework.test import APIClient

from gamedays.models import Club, Gameinfo, Gameday, League, Team, TeamCategory
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    SeasonFactory,
)
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches

PROGRESS_URL = "/api/game-progress/"
METRICS_URL = "/api/journey/club-metrics/"


class JourneyFanDisplayTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author = User.objects.create_user(username="journey-display-user")
        cls.season = SeasonFactory(name="2035", slug="2035-display")
        cls.league = League.objects.create(name="Display League", slug="display-league")
        cls.club = Club.objects.create(
            name="SV BVB 49 e.V.", display_name="Lichtenberg Lions"
        )
        cls.other_club = Club.objects.create(
            name="Nürnberg Renegades e.V.", display_name="Nürnberg Renegades"
        )
        cls.home = cls._team(
            "LL Herren",
            "SV BVB 49 e.V. Herren",
            club=cls.club,
            category=TeamCategory.ADULTS,
        )
        cls.away = cls._team(
            "NR Herren",
            "Nürnberg Renegades e.V. Herren",
            club=cls.other_club,
            category=TeamCategory.ADULTS,
            display_name="Nürnberg Renegades",
        )
        cls.gameday = GamedayFactory(
            season=cls.season,
            league=cls.league,
            date=timezone.now().date(),
            name="Display Day",
            status=Gameday.STATUS_PUBLISHED,
        )
        game = Gameinfo.objects.create(
            gameday=cls.gameday,
            scheduled=time(10, 0),
            field=1,
            officials=cls.home,
            status=Gameinfo.STATUS_COMPLETED,
        )
        game.gameresult_set.create(team=cls.home, isHome=True, fh=7, sh=0, pa=0)
        game.gameresult_set.create(team=cls.away, isHome=False, fh=0, sh=0, pa=7)
        cls.game = game

    @staticmethod
    def _team(name, description, *, club=None, category="", display_name=""):
        return Team.objects.create(
            name=name,
            description=description,
            location="Augsburg",
            club=club,
            category=category,
            display_name=display_name,
        )

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(self.author)
        pin_request_path_caches()

    # query-assertion-exempt: additive display contract; the feed's flat budget is pinned in test_progress_club_filter
    def test_progress_game_carries_resolved_home_and_away_display_names(self):
        with override("de"):
            response = self.client.get(PROGRESS_URL)

        assert response.status_code == 200, response.content
        row = next(
            item for item in response.json()["results"] if item["id"] == self.gameday.pk
        )
        game = next(item for item in row["games"] if item["id"] == self.game.pk)
        assert game["home_display"] == "Lichtenberg Lions Erwachsene"
        assert game["away_display"] == "Nürnberg Renegades"

    # query-assertion-exempt: serializer fallback outcome, not a query budget
    def test_progress_game_without_results_has_null_display_names(self):
        from journey.api.progress_serializers import GameinfoProgressSerializer

        empty = Gameinfo.objects.create(
            gameday=self.gameday,
            scheduled=time(11, 0),
            field=1,
            officials=self.home,
        )

        data = GameinfoProgressSerializer(empty).data

        assert data["home_display"] is None
        assert data["away_display"] is None

    # query-assertion-exempt: resolved collision display outcome, not a query budget
    def test_progress_display_names_keep_the_resolved_collision_badges(self):
        from journey.api.progress_serializers import GameinfoProgressSerializer

        club = Club.objects.create(name="Collision Club")
        home = self._team(
            "Collision Herren",
            "Collision Club Herren",
            club=club,
            category=TeamCategory.ADULTS,
        )
        away = self._team(
            "Collision U13",
            "Collision Club U13",
            club=club,
            category=TeamCategory.YOUTH_U13,
        )
        game = Gameinfo.objects.create(
            gameday=self.gameday,
            scheduled=time(11, 30),
            field=1,
            officials=self.home,
        )
        game.gameresult_set.create(team=home, isHome=True)
        game.gameresult_set.create(team=away, isHome=False)

        with override("de"):
            data = GameinfoProgressSerializer(game).data

        assert data["home_display"] == "Collision Club Erwachsene"
        assert data["away_display"] == "Collision Club U13"

    # query-assertion-exempt: additive display contract; the metrics query budget is pinned in test_club_metrics
    def test_club_metrics_options_and_selected_club_carry_display_name(self):
        response = self.client.get(METRICS_URL, {"club": self.club.slug})

        assert response.status_code == 200, response.content
        payload = response.json()
        options = {row["slug"]: row for row in payload["clubs"]}
        assert options[self.club.slug]["name"] == "SV BVB 49 e.V."
        assert options[self.club.slug]["display_name"] == "Lichtenberg Lions"
        assert payload["club"]["name"] == "SV BVB 49 e.V."
        assert payload["club"]["display_name"] == "Lichtenberg Lions"

    # query-assertion-exempt: ETag freshness outcome, not a query budget
    def test_progress_etag_changes_when_a_display_name_is_edited(self):
        etag = self.client.get(PROGRESS_URL)["ETag"]
        self.home.display_name = "Lichtenberg Lions II"
        self.home.save()

        response = self.client.get(PROGRESS_URL, HTTP_IF_NONE_MATCH=etag)
        assert response.status_code == 200
        assert response["ETag"] != etag

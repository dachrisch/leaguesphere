"""R0-3 (D15, D29): draft gamedays are hidden from everyone but staff and their
author on every read route; gameday create is for staff and existing authors."""

from datetime import date

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import Client, TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from gamedays.constants import LEAGUE_GAMEDAY_DETAIL, LEAGUE_GAMEDAY_GAME_DETAIL
from gamedays.models import Gameday
from gamedays.service.draft_visibility import (
    LEGACY_DEFAULT_AUTHOR_ID,
    hide_drafts,
    may_create_gameday,
    visible_scope,
)
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    GameresultFactory,
    LeagueFactory,
    SeasonFactory,
    TeamFactory,
)


class DraftVisibilityBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        # pk 1 is the legacy ``Gameday.author`` default: keep it out of the way.
        cls.legacy_default = User.objects.create_user(
            pk=LEGACY_DEFAULT_AUTHOR_ID, username="legacy-default"
        )
        cls.author = User.objects.create_user(username="author")
        cls.other = User.objects.create_user(username="other")
        cls.staff = User.objects.create_user(username="staff", is_staff=True)
        cls.draft = GamedayFactory(
            name="Draft day", status=Gameday.STATUS_DRAFT, author=cls.author
        )
        cls.published = GamedayFactory(
            name="Published day", status=Gameday.STATUS_PUBLISHED, author=cls.author
        )
        cls.draft_game = cls._game(cls.draft)
        cls.published_game = cls._game(cls.published)

    def setUp(self):
        # warm process-level caches (site config, health probe) so the query
        # counts do not depend on which test runs first
        cache.clear()
        APIClient().get("/api/gameday/list/")

    @staticmethod
    def _game(gameday):
        game = GameinfoFactory(gameday=gameday, officials=TeamFactory(name="Refs"))
        GameresultFactory(gameinfo=game, team=TeamFactory(name="H"), isHome=True)
        GameresultFactory(gameinfo=game, team=TeamFactory(name="A"), isHome=False)
        return game

    def client_for(self, user):
        client = APIClient()
        if user is not None:
            client.force_authenticate(user=user)
        return client

    def get_as(self, user, path):
        """GET ``path`` as ``user``; the HTML views read the session, the API the token."""
        if path.startswith("/gamedays/"):
            client = Client()
            if user is not None:
                client.force_login(user)
            return client.get(path)
        return self.client_for(user).get(path)


class TestHelper(DraftVisibilityBase):
    def test_scopes(self):
        with self.assertNumQueries(0):
            assert visible_scope(None) == ""
            assert visible_scope(self.staff) == "staff"
            assert visible_scope(self.author) == f"author:{self.author.pk}"
            assert visible_scope(self.legacy_default) == ""

    def test_hide_drafts_filters_per_actor(self):
        def names(user):
            return set(
                hide_drafts(Gameday.objects.all(), user).values_list("name", flat=True)
            )

        with self.assertNumQueries(4):
            assert names(None) == {"Published day"}
            assert names(self.other) == {"Published day"}
            assert names(self.author) == {"Draft day", "Published day"}
            assert names(self.staff) == {"Draft day", "Published day"}

    def test_user_one_is_not_a_draft_reader_by_accident(self):
        Gameday.objects.filter(pk=self.draft.pk).update(author=self.legacy_default)
        with self.assertNumQueries(1):
            names = set(
                hide_drafts(Gameday.objects.all(), self.legacy_default).values_list(
                    "name", flat=True
                )
            )
        assert names == {"Published day"}


class TestDraftReadRoutes(DraftVisibilityBase):
    def hidden_paths(self):
        d, g = self.draft.pk, self.draft_game.pk
        return [
            f"/api/gamedays/{d}/",
            f"/api/gameday/{d}/",
            f"/api/gamedays/{d}/details?get=schedule",
            f"/api/gameday/{d}/details?get=schedule",
            f"/api/gamedays/{d}/games/",
            f"/api/gameinfo/{g}/",
            f"/api/gamelog/{g}",
            f"/api/gamelog/{g}?other=1",
            f"/api/game/{g}/setup",
            f"/api/game/{g}/officials",
            f"/api/gameday/{d}/officials/Refs",
            f"/api/game/{g}/summary",
            f"/api/game/{g}/roster",
            reverse(LEAGUE_GAMEDAY_DETAIL, kwargs={"pk": d}),
            reverse(LEAGUE_GAMEDAY_GAME_DETAIL, kwargs={"gameday_pk": d, "pk": g}),
        ]

    def test_anonymous_and_other_users_get_404_on_every_route(self):
        for user in (None, self.other):
            for path in self.hidden_paths():
                with self.subTest(user=user, path=path):
                    response = self.get_as(user, path)
                    # summary/roster need a login: anonymous is refused first
                    allowed = (404, 401, 403) if user is None else (404,)
                    assert response.status_code in allowed, (path, response.status_code)

    def test_author_and_staff_still_see_the_draft(self):
        for user in (self.author, self.staff):
            for path in self.hidden_paths():
                with self.subTest(user=user, path=path):
                    assert self.get_as(user, path).status_code == 200, path

    def test_published_gameday_stays_public(self):
        client = self.client_for(None)
        p, g = self.published.pk, self.published_game.pk
        for path in (
            f"/api/gamedays/{p}/",
            f"/api/gameday/{p}/",
            f"/api/gamedays/{p}/games/",
            f"/api/gameinfo/{g}/",
            f"/api/gamelog/{g}",
            f"/api/game/{g}/setup",
        ):
            with self.subTest(path=path):
                assert client.get(path).status_code == 200, path

    def test_lists_drop_the_draft_for_everyone_but_author_and_staff(self):
        def ids(user, path):
            data = self.client_for(user).get(path).json()
            return {row["id"] for row in data["results"]}

        with self.assertNumQueries(12):
            assert ids(None, "/api/gamedays/") == {self.published.pk}
            assert ids(self.other, "/api/gamedays/") == {self.published.pk}
            assert ids(self.author, "/api/gamedays/") == {
                self.draft.pk,
                self.published.pk,
            }
            assert ids(self.staff, "/api/gamedays/") == {
                self.draft.pk,
                self.published.pk,
            }

    def test_today_list_route_hides_the_draft(self):
        with self.assertNumQueries(7):
            anonymous = self.client_for(None).get("/api/gameday/list/").json()
            author = self.client_for(self.author).get("/api/gameday/list/").json()
        listed = {row["id"] for row in anonymous}
        listed_author = {row["id"] for row in author}
        assert self.draft.pk not in listed
        assert {self.draft.pk, self.published.pk} <= listed_author

    def test_html_list_hides_the_draft(self):
        with self.assertNumQueries(5):
            anonymous = self.client.get(reverse("league-gameday-list"))
        assert b"Draft day" not in anonymous.content
        assert b"Published day" in anonymous.content

    # query-assertion-exempt: the snapshot count depends on its shared payload cache, which other shards warm
    def test_snapshot_never_returns_a_draft(self):
        response = self.client_for(None).get(
            "/api/snapshot/",
            {"status": "DRAFT", "date_from": "2000-01-01", "date_to": "2099-12-31"},
        )
        assert response.json()["gamedays"] == []


class TestListEtagIsPerAudience(DraftVisibilityBase):
    def test_etag_differs_by_scope_and_responses_are_private(self):
        with self.assertNumQueries(23):
            anonymous = self.client_for(None).get("/api/gamedays/")
            author = self.client_for(self.author).get("/api/gamedays/")
            staff = self.client_for(self.staff).get("/api/gamedays/")
            games_anon = self.client_for(None).get(
                f"/api/gamedays/{self.published.pk}/games/"
            )
            games_author = self.client_for(self.author).get(
                f"/api/gamedays/{self.published.pk}/games/"
            )
        assert anonymous["ETag"] != author["ETag"]
        assert author["ETag"] != staff["ETag"]
        assert games_anon["ETag"] != games_author["ETag"]
        for response in (anonymous, author, games_anon):
            assert "private" in response["Cache-Control"]
            assert "Cookie" in response["Vary"] and "Authorization" in response["Vary"]

    def test_a_304_only_within_one_audience(self):
        with self.assertNumQueries(7):
            anonymous = self.client_for(None).get("/api/gamedays/")
            same = self.client_for(None).get(
                "/api/gamedays/", HTTP_IF_NONE_MATCH=anonymous["ETag"]
            )
            cross = self.client_for(self.author).get(
                "/api/gamedays/", HTTP_IF_NONE_MATCH=anonymous["ETag"]
            )
        assert same.status_code == 304
        assert cross.status_code == 200


class TestCreateGate(TestCase):
    PAYLOAD_KEYS = ("name", "date", "start")

    @classmethod
    def setUpTestData(cls):
        cls.legacy_default = User.objects.create_user(
            pk=LEGACY_DEFAULT_AUTHOR_ID, username="legacy-default"
        )
        cls.season = SeasonFactory()
        cls.league = LeagueFactory()
        cls.author = User.objects.create_user(username="author")
        cls.newcomer = User.objects.create_user(username="newcomer")
        cls.staff = User.objects.create_user(username="staff", is_staff=True)
        GamedayFactory(author=cls.author, season=cls.season, league=cls.league)

    def setUp(self):
        cache.clear()
        self.post(self.staff, name="Warm up")  # warm process-level caches

    def post(self, user, name="New"):
        client = APIClient()
        if user is not None:
            client.force_authenticate(user=user)
        return client.post(
            "/api/gamedays/",
            {
                "name": name,
                "date": date(2027, 5, 1).isoformat(),
                "start": "09:00",
                "season": self.season.pk,
                "league": self.league.pk,
            },
            format="json",
        )

    # R3-2: ``gameday.create`` asks the rollout switch first (one cached read)

    def test_anonymous_is_refused(self):
        with self.assertNumQueries(1):
            assert self.post(None).status_code in (401, 403)

    def test_a_user_who_never_authored_a_gameday_gets_403(self):
        with self.assertNumQueries(2):
            assert self.post(self.newcomer).status_code == 403
        assert not Gameday.objects.filter(name="New").exists()

    def test_an_existing_author_creates(self):
        with self.assertNumQueries(6):
            response = self.post(self.author)
        assert response.status_code == 201

    def test_staff_creates(self):
        with self.assertNumQueries(5):
            response = self.post(self.staff)
        assert response.status_code == 201

    def test_user_one_is_not_an_author_by_accident(self):
        Gameday.objects.update(author=self.legacy_default)
        with self.assertNumQueries(0):
            assert may_create_gameday(self.legacy_default) is False


class TestHeadAndFeed(DraftVisibilityBase):
    def test_head_is_hidden_like_get_and_feed_hides_the_draft(self):
        d, g = self.draft.pk, self.draft_game.pk
        anonymous = self.client_for(None)
        author = self.client_for(self.author)
        with self.assertNumQueries(15):
            assert anonymous.head(f"/api/gameday/{d}/").status_code == 404
            assert anonymous.head(f"/api/gameinfo/{g}/").status_code == 404
            assert anonymous.get(f"/api/game/{g}/feed").status_code == 404
            assert author.get(f"/api/game/{g}/feed").status_code == 200
        response = author.get(f"/api/game/{g}/setup")
        assert "private" in response["Cache-Control"]

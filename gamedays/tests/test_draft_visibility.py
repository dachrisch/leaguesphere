"""R0-3 (D15, D29): draft gamedays are hidden from everyone but staff and their
author on every read route; gameday create is for staff and existing authors."""

from datetime import date

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import Client, TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from gamedays.constants import LEAGUE_GAMEDAY_DETAIL, LEAGUE_GAMEDAY_GAME_DETAIL
from gamedays.models import Gameday, Gameinfo
from gamedays.service.draft_visibility import (
    LEGACY_DEFAULT_AUTHOR_ID,
    hide_drafts,
    may_create_gameday,
    raise_if_game_hidden,
    raise_if_gameday_hidden,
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

        with self.assertNumQueries(7):
            assert names(None) == {"Published day"}
            assert names(self.other) == {"Published day"}
            assert names(self.author) == {"Draft day", "Published day"}
            assert names(self.staff) == {"Draft day", "Published day"}

    def test_user_one_is_not_a_draft_reader_by_accident(self):
        Gameday.objects.filter(pk=self.draft.pk).update(author=self.legacy_default)
        with self.assertNumQueries(2):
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

        with self.assertNumQueries(15):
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
        with self.assertNumQueries(8):
            anonymous = self.client_for(None).get("/api/gameday/list/").json()
            author = self.client_for(self.author).get("/api/gameday/list/").json()
        listed = {row["id"] for row in anonymous}
        listed_author = {row["id"] for row in author}
        assert self.draft.pk not in listed
        assert {self.draft.pk, self.published.pk} <= listed_author

    def test_html_list_hides_the_draft(self):
        with self.assertNumQueries(4):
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
        with self.assertNumQueries(28):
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
        with self.assertNumQueries(8):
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
        with self.assertNumQueries(16):
            assert anonymous.head(f"/api/gameday/{d}/").status_code == 404
            assert anonymous.head(f"/api/gameinfo/{g}/").status_code == 404
            assert anonymous.get(f"/api/game/{g}/feed").status_code == 404
            assert author.get(f"/api/game/{g}/feed").status_code == 200
        response = author.get(f"/api/game/{g}/setup")
        assert "private" in response["Cache-Control"]


class TestDraftVisibilityOn(TestCase):
    """R5-1 (D12, D33): with the ``visibility`` area *on*, a draft is visible to
    its author and to a ``gameday.read_draft`` grant in its league only."""

    @classmethod
    def setUpTestData(cls):
        from access.tests.world import World

        cache.clear()
        # pk 1 is the legacy ``Gameday.author`` default: keep the World's
        # author at a real pk so the author rule applies.
        User.objects.create_user(pk=LEGACY_DEFAULT_AUTHOR_ID, username="legacy-default")
        cls.w = World()
        cls.draft_game = cls.w.game(
            cls.w.draft, officials=cls.w.x, plays=(cls.w.y, cls.w.z)
        )
        cls.b_draft = cls.w.gameday(cls.w.b, Gameday.STATUS_DRAFT)
        cls.b_draft_game = cls.w.game(
            cls.b_draft, officials=cls.w.z, plays=(cls.w.x, cls.w.y)
        )
        cls.la_a = cls.w.user_with("la-a", preset="LEAGUE_ADMIN", league=cls.w.a)
        cls.la_b = cls.w.user_with("la-b", preset="LEAGUE_ADMIN", league=cls.w.b)
        cls.staff = User.objects.create_user("staff-no-grant", is_staff=True)

    def setUp(self):
        cache.clear()

    def _on(self, *leagues):
        from access.service.rollout import set_rollout

        for league in leagues:
            set_rollout(league=league, area="visibility", mode="on")

    def get(self, user, path):
        if path.startswith("/gamedays/"):
            client = Client()
            if user is not None:
                client.force_login(user)
            return client.get(path)
        client = APIClient()
        if user is not None:
            client.force_authenticate(user=user)
        return client.get(path)

    def draft_paths(self, gameday, game):
        return [
            f"/api/gamedays/{gameday.pk}/",
            f"/api/gameday/{gameday.pk}/",
            f"/api/gamedays/{gameday.pk}/details?get=schedule",
            f"/api/gamedays/{gameday.pk}/games/",
            f"/api/gameinfo/{game.pk}/",
            f"/api/gamelog/{game.pk}",
            f"/api/game/{game.pk}/setup",
            f"/api/game/{game.pk}/officials",
            f"/api/game/{game.pk}/summary",
            f"/api/game/{game.pk}/roster",
            reverse(LEAGUE_GAMEDAY_DETAIL, kwargs={"pk": gameday.pk}),
            reverse(
                LEAGUE_GAMEDAY_GAME_DETAIL,
                kwargs={"gameday_pk": gameday.pk, "pk": game.pk},
            ),
        ]

    # query-assertion-exempt: route/state coverage; the rule's query budget is pinned in test_off_costs_one_rollout_query_and_on_adds_the_grant_query and the R0-3 pins.
    def test_anonymous_never_sees_a_draft_or_its_games(self):
        self._on(self.w.a, self.w.b)
        login_gated = {"/api/game/{}/summary", "/api/game/{}/roster"}
        for path in self.draft_paths(self.w.draft, self.draft_game):
            with self.subTest(path=path):
                status = self.get(None, path).status_code
                if any(
                    path.startswith(p.format(self.draft_game.pk)) for p in login_gated
                ):
                    # those routes answer the login first for an anonymous user
                    assert status in (401, 403), path
                else:
                    assert status == 404, path

    # query-assertion-exempt: route/state coverage; the rule's query budget is pinned in test_off_costs_one_rollout_query_and_on_adds_the_grant_query and the R0-3 pins.
    def test_author_and_granted_league_admin_see_the_draft(self):
        self._on(self.w.a)
        for user in (self.w.author, self.la_a.user):
            for path in self.draft_paths(self.w.draft, self.draft_game):
                with self.subTest(user=user.username, path=path):
                    assert self.get(user, path).status_code == 200, path

    # query-assertion-exempt: route/state coverage; the rule's query budget is pinned in test_off_costs_one_rollout_query_and_on_adds_the_grant_query and the R0-3 pins.
    def test_staff_without_a_grant_is_narrowed_in_an_on_league(self):
        self._on(self.w.a)
        for path in self.draft_paths(self.w.draft, self.draft_game):
            with self.subTest(path=path):
                assert self.get(self.staff, path).status_code == 404, path

    # query-assertion-exempt: route/state coverage; the rule's query budget is pinned in test_off_costs_one_rollout_query_and_on_adds_the_grant_query and the R0-3 pins.
    def test_another_leagues_admin_gets_404_on_both_sides(self):
        self._on(self.w.a, self.w.b)
        for user, gameday, game in (
            (self.la_b.user, self.w.draft, self.draft_game),
            (self.la_a.user, self.b_draft, self.b_draft_game),
        ):
            for path in self.draft_paths(gameday, game):
                with self.subTest(user=user.username, path=path):
                    assert self.get(user, path).status_code == 404, path

    # query-assertion-exempt: route/state coverage; the rule's query budget is pinned in test_off_costs_one_rollout_query_and_on_adds_the_grant_query and the R0-3 pins.
    def test_granted_admin_sees_the_draft_in_the_list_only_in_its_league(self):
        self._on(self.w.b)
        listed = {
            row["id"]
            for row in self.get(self.la_b.user, "/api/gamedays/").json()["results"]
        }
        assert self.b_draft.pk in listed
        assert self.w.draft.pk not in listed  # league A is off: legacy hides it

    # query-assertion-exempt: route/state coverage; the rule's query budget is pinned in test_off_costs_one_rollout_query_and_on_adds_the_grant_query and the R0-3 pins.
    def test_a_league_off_keeps_the_legacy_rule_for_staff(self):
        self._on(self.w.a)
        assert (
            self.get(self.staff, f"/api/gamedays/{self.w.draft.pk}/").status_code == 404
        )
        # B is off: staff see its draft as before
        assert (
            self.get(self.staff, f"/api/gamedays/{self.b_draft.pk}/").status_code == 200
        )

    # query-assertion-exempt: route/state coverage; the rule's query budget is pinned in test_off_costs_one_rollout_query_and_on_adds_the_grant_query and the R0-3 pins.
    def test_public_list_is_byte_identical_with_visibility_on(self):
        anonymous = APIClient()
        off = anonymous.get("/api/gamedays/")
        self._on(self.w.a, self.w.b)
        on = anonymous.get("/api/gamedays/")
        assert off.content == on.content
        assert off["ETag"] == on["ETag"]

    # query-assertion-exempt: ordering regression; the list routes' query budget is pinned in test_off_costs_one_rollout_query_and_on_adds_the_grant_query.
    def test_public_lists_order_same_date_and_name_by_pk(self):
        anonymous = APIClient()
        expected = [self.w.gd.pk, self.w.other_gd.pk, self.w.gd_b.pk]
        off = anonymous.get("/api/gamedays/")
        assert [row["id"] for row in off.json()["results"]] == expected
        self._on(self.w.a, self.w.b)
        on = anonymous.get("/api/gamedays/")
        assert [row["id"] for row in on.json()["results"]] == expected
        first = Gameday.objects.create(
            name="today",
            season=self.w.season,
            league=self.w.a,
            date=date.today(),
            start=self.w.gd.start,
            author=self.w.author,
            status=Gameday.STATUS_PUBLISHED,
        )
        second = Gameday.objects.create(
            name="today",
            season=self.w.season,
            league=self.w.a,
            date=date.today(),
            start=self.w.gd.start,
            author=self.w.author,
            status=Gameday.STATUS_PUBLISHED,
        )
        legacy = anonymous.get("/api/gameday/list/")
        assert [row["id"] for row in legacy.json()] == [first.pk, second.pk]

    def test_off_costs_one_rollout_query_and_on_adds_the_grant_query(self):
        from core.authz import Actor

        plain = User.objects.create_user("plain-reader")
        with self.assertNumQueries(2):  # one rollout load + one gameday query
            list(Gameday.objects.visible_to(Actor(user=plain)))
        self._on(self.w.a)
        with self.assertNumQueries(3):  # + one grants query
            list(Gameday.objects.visible_to(Actor(user=plain)))

    # query-assertion-exempt: route/state coverage; the rule's query budget is pinned in test_off_costs_one_rollout_query_and_on_adds_the_grant_query and the R0-3 pins.
    def test_shadow_records_the_id_comparison(self):
        from access.service.rollout import set_rollout
        from core.authz import register_shadow, unregister_shadow

        set_rollout(league=self.w.a, area="visibility", mode="shadow")
        seen = []
        from core.authz import port

        previous = port._shadow
        register_shadow(lambda *args: seen.append(args))
        self.addCleanup(
            lambda: register_shadow(previous) if previous else unregister_shadow()
        )
        list(Gameday.objects.visible_to(self.la_a))
        # la_a is the league admin of A, not the author: legacy refuses the
        # draft, the kernel allows it in the shadow league -> a widening.
        assert any(
            legacy is False and new is True
            for _actor, _action, _obj, _league, legacy, new in seen
        )


class TestRuleBranches(TestCase):
    """Direct branches of the single rule (visible_scope, 404 helpers, shadow)."""

    @classmethod
    def setUpTestData(cls):
        from access.tests.world import World

        cache.clear()
        cls.legacy_default = User.objects.create_user(
            pk=LEGACY_DEFAULT_AUTHOR_ID, username="legacy-default"
        )
        cls.w = World()
        cls.plain = User.objects.create_user("plain-matrix")
        cls.staff = User.objects.create_user("staff-matrix", is_staff=True)
        cls.system = cls.w.user_with("sys-matrix", preset="SYSTEM_ADMIN")
        cls.la_a = cls.w.user_with("la-matrix", preset="LEAGUE_ADMIN", league=cls.w.a)
        cls.la_b = cls.w.user_with("la-b-matrix", preset="LEAGUE_ADMIN", league=cls.w.b)
        cls.b_draft = cls.w.gameday(cls.w.b, Gameday.STATUS_DRAFT)
        cls.draft_game1 = cls.w.game(
            cls.w.draft, officials=cls.w.x, plays=(cls.w.y, cls.w.z)
        )
        cls.draft_game2 = cls.w.game(
            cls.w.draft, officials=cls.w.y, plays=(cls.w.x, cls.w.z)
        )

    def setUp(self):
        cache.clear()

    def _warm(self, actor):
        # compute the rule, then read the scope that reads the cached rule
        list(Gameday.objects.visible_to(actor))

    @staticmethod
    def _on(league):
        from access.service.rollout import set_rollout

        set_rollout(league=league, area="visibility", mode="on")

    def test_visible_scope_matrix_when_a_league_is_on(self):
        from core.authz import Actor

        self._on(self.w.a)
        scopes = {}
        with self.assertNumQueries(12):
            for name, actor in {
                "plain": Actor(user=self.plain),
                "staff": Actor(user=self.staff),
                "system": self.system,
                "grant": self.la_a,
            }.items():
                self._warm(actor)
                scopes[name] = visible_scope(actor)
        assert scopes["plain"].startswith("on:")
        assert scopes["plain"].endswith(f"author:{self.plain.pk}")
        assert scopes["staff"].startswith("staff|on:")
        assert scopes["system"].startswith("sys|on:")
        assert scopes["grant"].startswith("grant:")

    def test_visible_scope_off_without_author_is_empty(self):
        from core.authz import Actor

        actor = Actor(user=self.legacy_default)
        with self.assertNumQueries(2):
            self._warm(actor)
        assert visible_scope(actor) == ""

    def test_visible_scope_on_without_any_marker(self):
        from core.authz import Actor

        self._on(self.w.a)
        actor = Actor(user=self.legacy_default)
        with self.assertNumQueries(3):
            self._warm(actor)
        scope = visible_scope(actor)
        assert scope.startswith("on:")
        assert "author" not in scope and "staff" not in scope
        assert not scope.startswith("sys") and not scope.startswith("grant")

    def test_a_public_feed_costs_no_lookup(self):
        from gamedays.service.draft_visibility import visible_q

        with self.assertNumQueries(0):
            visible_q(self.plain, legacy_public=True)

    def test_raise_helpers_pass_an_unknown_id(self):
        with self.assertNumQueries(2):
            raise_if_game_hidden(None, 999_999)
            raise_if_gameday_hidden(None, 999_999)

    # query-assertion-exempt: per-actor semantic matrix; the rule's budget is pinned in test_off_costs_one_rollout_query_and_on_adds_the_grant_query.
    def test_visible_q_staff_platform_grant_and_legacy_public(self):
        from access.service.rollout import set_rollout

        set_rollout(league=self.w.b, area="visibility", mode="on")

        def ids(who, legacy_public=False):
            return set(
                hide_drafts(
                    Gameday.objects.all(), who, legacy_public=legacy_public
                ).values_list("pk", flat=True)
            )

        published = {g.pk for g in Gameday.objects.exclude(status=Gameday.STATUS_DRAFT)}
        # a grant in the on league: the B draft; the A draft stays hidden (off)
        assert ids(self.la_b) == published | {self.b_draft.pk}
        # a grant in the off league: no draft
        assert ids(self.la_a) == published
        # a platform grant, on league only
        assert ids(self.system) == published | {self.b_draft.pk}
        # staff see every draft except the on league (B)
        assert ids(self.staff) == published | {self.w.draft.pk}
        # the author sees a draft in the on league
        assert ids(self.w.author) == published | {self.w.draft.pk, self.b_draft.pk}
        # a public route (D3) never widens: drafts stay hidden in every mode
        for who in (self.w.author, self.la_b, self.system, self.la_a):
            assert ids(who, legacy_public=True) == published

    # query-assertion-exempt: per-actor semantic matrix; the rule's budget is pinned in test_off_costs_one_rollout_query_and_on_adds_the_grant_query.
    def test_visible_q_staff_sees_all_drafts_when_every_league_is_off(self):
        assert set(
            hide_drafts(Gameday.objects.all(), self.staff).values_list("pk", flat=True)
        ) == set(Gameday.objects.values_list("pk", flat=True))
        assert set(
            hide_drafts(
                Gameday.objects.all(), self.w.author, legacy_public=True
            ).values_list("pk", flat=True)
        ) == set(
            Gameday.objects.exclude(status=Gameday.STATUS_DRAFT).values_list(
                "pk", flat=True
            )
        )

    def test_shadow_dedupes_a_gameday_with_several_games(self):
        from access.service.rollout import set_rollout
        from core.authz import register_shadow, unregister_shadow

        set_rollout(league=self.w.a, area="visibility", mode="shadow")
        seen = []
        from core.authz import port

        previous = port._shadow
        register_shadow(lambda *args: seen.append(args))
        self.addCleanup(
            lambda: register_shadow(previous) if previous else unregister_shadow()
        )
        with self.assertNumQueries(3):
            hide_drafts(Gameinfo.objects.all(), self.la_a, "gameday__")
        assert len(seen) == 1  # two games, one gameday id


class TestRuleCacheBranches(TestCase):
    """The two defensive branches of the single rule: a ``None`` actor and a
    warm rollout map (the ETag and the view share one per-request actor)."""

    @classmethod
    def setUpTestData(cls):
        from access.tests.world import World

        cls.w = World()
        cls.plain = User.objects.create_user("cache-plain")

    def test_none_actor_and_a_warm_rollout_map(self):
        from core.authz import Actor, mode_for
        from gamedays.service.draft_visibility import _league_modes

        assert visible_scope(None) == ""
        actor = Actor(user=self.plain)
        # the first mode_for loads the map; the second _league_modes sees it
        with self.assertNumQueries(1):
            mode_for(actor, "gameday.read_draft", None, self.w.a.pk)
            assert isinstance(_league_modes(actor), dict)


class TestDetailShadow(TestCase):
    """R5-1: the detail routes' 404 decision also reaches the shadow counters."""

    @classmethod
    def setUpTestData(cls):
        from access.tests.world import World

        User.objects.create_user(pk=LEGACY_DEFAULT_AUTHOR_ID, username="legacy-default")
        cls.w = World()
        cls.la_a = cls.w.user_with("detail-la", preset="LEAGUE_ADMIN", league=cls.w.a)
        cls.staff = User.objects.create_user("detail-staff", is_staff=True)

    def test_a_detail_404_is_recorded_as_a_widening(self):
        from django.http import Http404

        from access.service.rollout import set_rollout
        from core.authz import port, register_shadow, unregister_shadow

        set_rollout(league=self.w.a, area="visibility", mode="shadow")
        seen = []
        previous = port._shadow
        register_shadow(lambda *args: seen.append(args))
        self.addCleanup(
            lambda: register_shadow(previous) if previous else unregister_shadow()
        )
        with self.assertNumQueries(3):  # rollout + grants + the row
            with self.assertRaises(Http404):
                raise_if_gameday_hidden(self.la_a, self.w.draft.pk)
        assert any(
            legacy is False and new is True
            for _actor, _action, _obj, _league, legacy, new in seen
        )

    def test_a_staff_detail_in_shadow_also_records(self):
        from access.service.rollout import set_rollout
        from core.authz import port, register_shadow, unregister_shadow

        set_rollout(league=self.w.a, area="visibility", mode="shadow")
        seen = []
        previous = port._shadow
        register_shadow(lambda *args: seen.append(args))
        self.addCleanup(
            lambda: register_shadow(previous) if previous else unregister_shadow()
        )
        with self.assertNumQueries(3):  # rollout + grants + the row (no early return)
            raise_if_gameday_hidden(self.staff, self.w.draft.pk)  # legacy: visible
        # a raw staff actor is a narrowing under the new rule (no grant), but
        # the legacy answer decides and the comparison is still recorded.
        assert any(
            legacy is True and new is False
            for _actor, _action, _obj, _league, legacy, new in seen
        )

"""``GET /api/nav/search/``: omnisearch over catalogue entries and entities."""

from datetime import date
from types import SimpleNamespace
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import AnonymousUser, User
from django.db import connection
from django.test import RequestFactory, SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from knox.models import AuthToken
from rest_framework.test import APIClient
from rest_framework.throttling import ScopedRateThrottle

from gamedays.models import Gameday
from gamedays.tests.setup_factories.request_caches import (
    pin_request_path_caches,
)
from gamedays.tests.setup_factories.factories import (
    ClubFactory,
    GamedayFactory,
    LeagueFactory,
    SeasonFactory,
    TeamFactory,
)
from league_manager.navigation import NavCatalogue
from league_manager.navigation_api import (
    DEFAULT_LIMIT,
    MAX_LIMIT,
    THROTTLE_SCOPE,
    NavCatalogueView,
    NavSearchView,
    _club_items,
    _gameday_items,
    _limit_from,
    _team_items,
)
from officials.constants import MOODLE_LOGGED_IN_USER

SEARCH_URL = "/api/nav/search/"
CATALOGUE_URL = "/api/nav/catalogue/"


def _groups(response):
    return {group["key"]: group for group in response.json()["groups"]}


class NavSearchConfigTests(SimpleTestCase):
    def test_throttle_scope_is_configured(self):
        assert (
            settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"][THROTTLE_SCOPE]
            == "60/min"
        )
        assert NavSearchView.throttle_scope == THROTTLE_SCOPE
        assert NavSearchView.throttle_classes == [ScopedRateThrottle]
        assert NavSearchView.public_read is True

    def test_limit_parser_defaults_and_caps(self):
        def limit_of(raw):
            params = {} if raw is None else {"limit": raw}
            return _limit_from(SimpleNamespace(query_params=params))

        assert limit_of(None) == DEFAULT_LIMIT
        assert limit_of("abc") == DEFAULT_LIMIT
        assert limit_of("0") == DEFAULT_LIMIT
        assert limit_of("2") == 2
        assert limit_of("99") == MAX_LIMIT

    def test_url_is_mounted(self):
        assert reverse("api-nav-search") == SEARCH_URL


class NavSearchBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.season = SeasonFactory(name="2026")
        cls.league = LeagueFactory(name="Testliga")
        cls.staff = User.objects.create_user("staff", is_staff=True)
        cls.user = User.objects.create_user("user")
        cls.team = TeamFactory(name="Dragons", description="Zenith Dragons")
        cls.published = GamedayFactory(
            name="Dragons Cup",
            date=date(2026, 6, 15),
            season=cls.season,
            league=cls.league,
            status=Gameday.STATUS_PUBLISHED,
        )
        cls.draft = GamedayFactory(
            name="Dragons Draft",
            date=date(2026, 6, 16),
            season=cls.season,
            league=cls.league,
            status=Gameday.STATUS_DRAFT,
            author=cls.staff,
        )

    def setUp(self):
        pin_request_path_caches()


class GuestAndPermissionTests(NavSearchBase):
    def test_guest_gets_public_pages_actions_account_and_entities(self):
        with self.assertNumQueries(4):
            response = self.client.get(SEARCH_URL, {"q": "dragons"})

        assert response.status_code == 200
        body = response.json()
        assert body["query"] == "dragons"
        groups = _groups(response)
        assert [group["key"] for group in body["groups"]] == [
            "pages",
            "actions",
            "entities",
            "account",
        ]
        assert groups["pages"]["label"] == "Seiten"
        assert groups["actions"]["label"] == "Aktionen"
        assert groups["entities"]["label"] == "Spieltage & Teams"
        assert groups["account"]["label"] == "Konto"
        assert body["total"] == sum(len(group["items"]) for group in body["groups"])

        entity_items = groups["entities"]["items"]
        kinds = [item["kind"] for item in entity_items]
        assert kinds == ["club", "team", "gameday"]
        club, team, gameday = entity_items
        assert club["id"] == f"club-{self.team.club.pk}"
        assert club["label"] == "Zenith Dragons"
        assert club["sublabel"] == "Verein"
        assert club["url"] == reverse(
            "club-detail", kwargs={"slug": self.team.club.slug}
        )
        assert club["method"] == "get"
        assert team["id"] == f"team-{self.team.pk}"
        assert team["label"] == "Zenith Dragons"
        assert team["sublabel"] == "Team"
        assert team["url"] == f"/club/{self.team.club.slug}/team/{self.team.pk}/list/"
        assert team["method"] == "get"
        assert gameday["id"] == f"gameday-{self.published.pk}"
        assert gameday["label"] == "Dragons Cup"
        assert gameday["sublabel"] == "15.06.2026 · Testliga"
        assert gameday["url"] == reverse(
            "league-gameday-detail", kwargs={"pk": self.published.pk}
        )
        assert gameday["method"] == "get"
        assert all(item["kind"] == "page" for item in groups["pages"]["items"])

    def test_anonymous_never_sees_staff_pages_or_draft_gamedays(self):
        with self.assertNumQueries(8):
            pages = self.client.get(SEARCH_URL, {"q": "Backend"})
            drafts = self.client.get(SEARCH_URL, {"q": "Dragons"})

        assert _groups(pages)["pages"]["items"] == []
        gameday_labels = [
            item["label"]
            for item in _groups(drafts)["entities"]["items"]
            if item["kind"] == "gameday"
        ]
        assert gameday_labels == ["Dragons Cup"]

    def test_anonymous_account_and_actions_have_no_signed_in_entries(self):
        with self.assertNumQueries(1):
            response = self.client.get(SEARCH_URL, {"q": ""})

        groups = _groups(response)
        action_ids = {item["id"] for item in groups["actions"]["items"]}
        assert "action-league-manager-nav-switch-season" in action_ids
        assert "action-league-manager-nav-choose-league" in action_ids
        assert "action-league-manager-nav-create-gameday" not in action_ids
        account_ids = {item["id"] for item in groups["account"]["items"]}
        assert "account-league-manager-nav-sign-in" in account_ids
        assert "account-league-manager-nav-logout" not in account_ids

    def test_signed_in_user_gets_logout_but_no_staff_pages_or_create_action(self):
        self.client.force_login(self.user)
        with self.assertNumQueries(21):
            pages = self.client.get(SEARCH_URL, {"q": "Backend"})
            account = self.client.get(SEARCH_URL, {"q": "Abmelden"})
            action = self.client.get(SEARCH_URL, {"q": "Spieltag anlegen"})

        assert _groups(pages)["pages"]["items"] == []
        account_items = _groups(account)["account"]["items"]
        assert any(
            item["id"] == "account-league-manager-nav-logout"
            and item["method"] == "post"
            for item in account_items
        )
        action_ids = {item["id"] for item in _groups(action)["actions"]["items"]}
        assert "action-league-manager-nav-create-gameday" not in action_ids

    def test_staff_sees_staff_pages_draft_gamedays_and_create_action(self):
        self.client.force_login(self.staff)
        with self.assertNumQueries(21):
            pages = self.client.get(SEARCH_URL, {"q": "Backend"})
            entities = self.client.get(SEARCH_URL, {"q": "Dragons"})
            actions = self.client.get(SEARCH_URL, {"q": "Spieltag anlegen"})

        page_items = _groups(pages)["pages"]["items"]
        assert [item["id"] for item in page_items] == ["orga-gamedays-menu-backend"]
        gameday_labels = [
            item["label"]
            for item in _groups(entities)["entities"]["items"]
            if item["kind"] == "gameday"
        ]
        assert gameday_labels == ["Dragons Draft", "Dragons Cup"]
        create = _groups(actions)["actions"]["items"]
        assert [item["id"] for item in create] == [
            "action-league-manager-nav-create-gameday"
        ]
        assert create[0]["url"] == reverse("league-gameday-create-chooser")
        assert create[0]["method"] == "get"

    def test_knox_token_authentication_gets_the_signed_in_catalogue(self):
        client = APIClient()
        token = AuthToken.objects.create(self.user)[1]
        client.credentials(HTTP_AUTHORIZATION=f"Token {token}")
        with self.assertNumQueries(7):
            response = client.get(SEARCH_URL, {"q": "Abmelden"})

        account_items = _groups(response)["account"]["items"]
        assert any(
            item["id"] == "account-league-manager-nav-logout" for item in account_items
        )

    def test_draft_by_author_is_visible_to_its_author_only(self):
        author = User.objects.create_user("author")
        own_draft = GamedayFactory(
            name="Dragons Secret",
            date=date(2026, 7, 1),
            season=self.season,
            league=self.league,
            status=Gameday.STATUS_DRAFT,
            author=author,
        )
        self.client.force_login(author)
        with self.assertNumQueries(7):
            response = self.client.get(SEARCH_URL, {"q": "Dragons Secret"})

        labels = [
            item["label"]
            for item in _groups(response)["entities"]["items"]
            if item["kind"] == "gameday"
        ]
        assert labels == [own_draft.name]

    def test_english_group_labels_come_from_the_catalog(self):
        self.client.cookies["django_language"] = "en"
        with self.assertNumQueries(4):
            response = self.client.get(SEARCH_URL, {"q": "dragons"})

        groups = _groups(response)
        assert groups["pages"]["label"] == "Pages"
        assert groups["actions"]["label"] == "Actions"
        assert groups["entities"]["label"] == "Gamedays & teams"
        assert groups["account"]["label"] == "Account"


class EmptyAndShortQueryTests(NavSearchBase):
    def test_empty_query_returns_no_pages_and_no_entities(self):
        with self.assertNumQueries(1):
            response = self.client.get(SEARCH_URL, {"q": ""})

        body = response.json()
        assert body["query"] == ""
        groups = _groups(response)
        assert groups["pages"]["items"] == []
        assert groups["entities"]["items"] == []
        assert groups["actions"]["items"]
        assert body["total"] == sum(len(group["items"]) for group in body["groups"])

    def test_short_query_skips_entities_but_still_matches_catalogue(self):
        with self.assertNumQueries(1):
            response = self.client.get(SEARCH_URL, {"q": "a"})

        groups = _groups(response)
        assert groups["entities"]["items"] == []
        assert groups["pages"]["items"]

    def test_team_and_gameday_helpers_issue_one_query_each(self):
        Teams = [
            TeamFactory(name=f"Bulk{i}", description=f"Bulk Team {i}")
            for i in range(20)
        ]
        assert len(Teams) == 20
        with self.assertNumQueries(1):
            clubs = _club_items("Bulk", 10)
        assert len(clubs) == 10
        with self.assertNumQueries(1):
            teams = _team_items("Bulk", 10)
        assert len(teams) == 10

        request = RequestFactory().get(SEARCH_URL)
        request.user = AnonymousUser()
        with self.assertNumQueries(1):
            gamedays = _gameday_items(request, "Dragons", 10)
        assert [item["label"] for item in gamedays] == ["Dragons Cup"]

    def test_club_items_find_a_club_and_link_to_its_page(self):
        club = ClubFactory(name="Munich Spatzen e.V.")
        with self.assertNumQueries(4):
            response = self.client.get(SEARCH_URL, {"q": "munich spatzen"})

        club_items = [
            item
            for item in _groups(response)["entities"]["items"]
            if item["kind"] == "club"
        ]
        assert club_items == [
            {
                "id": f"club-{club.pk}",
                "kind": "club",
                "label": "Munich Spatzen e.V.",
                "sublabel": "Verein",
                "url": reverse("club-detail", kwargs={"slug": club.slug}),
                "method": "get",
            }
        ]


class LimitTests(NavSearchBase):
    def test_catalogue_groups_respect_default_and_explicit_limit(self):
        entries = [
            {
                "id": f"page-{index}",
                "kind": "page",
                "label": f"Seite {index}",
                "section": "Bereich",
                "url": f"/page/{index}/",
                "keywords": ["seite"],
            }
            for index in range(15)
        ]
        entries.append(
            {
                "id": "ignored-other",
                "kind": "other",
                "label": "Seite other",
                "section": "Bereich",
                "url": "/other/",
                "keywords": ["seite"],
            }
        )
        catalogue = NavCatalogue(entries=entries)
        with mock.patch(
            "league_manager.navigation_api.build_nav_catalogue",
            return_value=catalogue,
        ):
            with self.assertNumQueries(0):
                default = self.client.get(SEARCH_URL, {"q": "e"})
                explicit = self.client.get(SEARCH_URL, {"q": "e", "limit": "3"})
                capped = self.client.get(SEARCH_URL, {"q": "e", "limit": "99"})

        assert len(_groups(default)["pages"]["items"]) == DEFAULT_LIMIT
        assert len(_groups(explicit)["pages"]["items"]) == 3
        assert len(_groups(capped)["pages"]["items"]) == MAX_LIMIT

    def test_entity_groups_cap_at_limit_each_type(self):
        for index in range(15):
            TeamFactory(name=f"Cap Team {index}", description=f"Cap Team {index}")
            GamedayFactory(
                name=f"Cap Gameday {index}",
                date=date(2026, 8, 1),
                season=self.season,
                league=self.league,
                status=Gameday.STATUS_PUBLISHED,
            )
        with self.assertNumQueries(12):
            default = self.client.get(SEARCH_URL, {"q": "Cap"})
            explicit = self.client.get(SEARCH_URL, {"q": "Cap", "limit": "2"})
            capped = self.client.get(SEARCH_URL, {"q": "Cap", "limit": "99"})

        for response, expected in (
            (default, DEFAULT_LIMIT),
            (explicit, 2),
            (capped, MAX_LIMIT),
        ):
            items = _groups(response)["entities"]["items"]
            assert sum(item["kind"] == "team" for item in items) == expected
            assert sum(item["kind"] == "gameday" for item in items) == expected


class QueryCountTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.season = SeasonFactory(name="2026")
        cls.league = LeagueFactory(name="Testliga")

    def setUp(self):
        pin_request_path_caches()

    def test_query_count_is_constant_for_one_vs_twenty_matches(self):
        TeamFactory(name="Match Team 1", description="Match Team 1")
        GamedayFactory(
            name="Match Gameday 1",
            date=date(2026, 6, 15),
            season=self.season,
            league=self.league,
        )
        with CaptureQueriesContext(connection) as first:
            response = self.client.get(SEARCH_URL, {"q": "Match", "limit": "10"})
        assert response.status_code == 200
        assert len(_groups(response)["entities"]["items"]) == 3

        for index in range(2, 21):
            TeamFactory(
                name=f"Match Team {index}",
                description=f"Match Team {index}",
            )
            GamedayFactory(
                name=f"Match Gameday {index}",
                date=date(2026, 6, 15),
                season=self.season,
                league=self.league,
            )
        with self.assertNumQueries(len(first)):
            second = self.client.get(SEARCH_URL, {"q": "Match", "limit": "10"})
        assert len(_groups(second)["entities"]["items"]) == 30


class NavCatalogueTests(NavSearchBase):
    def test_url_and_read_only_contract(self):
        assert reverse("api-nav-catalogue") == CATALOGUE_URL
        assert NavCatalogueView.public_read is True
        assert NavCatalogueView.throttle_scope == THROTTLE_SCOPE
        with self.assertNumQueries(0):
            assert self.client.post(CATALOGUE_URL).status_code == 405

    def test_guest_gets_the_public_sections_and_no_access_links(self):
        with self.assertNumQueries(1):
            response = self.client.get(CATALOGUE_URL)

        assert response.status_code == 200
        body = response.json()
        assert set(body) == {"sections", "access", "notifications"}
        assert body["access"] is None
        assert body["notifications"] is None
        keys = [section["key"] for section in body["sections"]]
        assert "spieltage" in keys
        assert "orga" not in keys
        for section in body["sections"]:
            assert section["name"] and section["items"]
            for item in section["items"]:
                assert set(item) == {"id", "label", "url", "static"}

    def test_moodle_only_referee_gets_what_a_guest_gets(self):
        guest = self.client.get(CATALOGUE_URL).json()
        session = self.client.session
        session[MOODLE_LOGGED_IN_USER] = 1
        session.save()

        with self.assertNumQueries(2):  # the session, then the league menu
            body = self.client.get(CATALOGUE_URL).json()
        assert body == guest

    def test_staff_gets_more_sections_and_the_cost_ignores_the_data(self):
        guest = self.client.get(CATALOGUE_URL).json()
        self.client.force_login(self.staff)
        self.client.get(CATALOGUE_URL)  # warm the per-user caches
        with CaptureQueriesContext(connection) as few:
            body = self.client.get(CATALOGUE_URL).json()
        assert len(body["sections"]) > len(guest["sections"])

        for number in range(5):
            GamedayFactory(
                name=f"Extra {number}", season=self.season, league=self.league
            )
            TeamFactory(name=f"Extra {number}")
        with self.assertNumQueries(len(few)):
            assert self.client.get(CATALOGUE_URL).json() == body

    def test_access_links_and_open_requests(self):
        header = {"my_url": "/m/", "inbox_url": "/i/", "count": 3}
        self.client.force_login(self.user)
        with (
            mock.patch(
                "access.templatetags.access_header._compute_access_header",
                return_value=header,
            ),
            self.assertNumQueries(3),  # session, user, league menu
        ):
            body = self.client.get(CATALOGUE_URL).json()

        assert body["access"] == {
            "my_url": "/m/",
            "inbox_url": "/i/",
            "open_requests": 3,
        }
        assert body["notifications"] == {
            "unread_count": 0,
            "url": "/notifications/",
        }

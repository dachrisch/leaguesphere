"""Characterization pins for the officials self-service module.

These tests exist to be *unchanged* by the N4 BE1 extraction: they pin the
behaviour of the module's predicates, the ``next`` redirect sanitizer and the
query counts of every write view, so a move into ``officials/selfservice/``
cannot silently change behaviour.

They deliberately do not restate the behavioural suites in
``test_selfservice_views.py`` / ``test_selfservice_gate.py``; they add the
query-count witnesses and the branch matrix that the move needs.
"""

from datetime import date, datetime

from django.contrib.auth.models import AnonymousUser
from django.core.cache import cache, caches
from django.test import Client, RequestFactory, TestCase
from django.urls import reverse

from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import (
    GamedayFactory,
    GameinfoFactory,
    GameOfficialFactory,
    TeamFactory,
)
from officials.constants import MOODLE_LOGGED_IN_USER
from officials.tests.setup_factories.db_setup_officials import DbSetupOfficials
from officials.tests.setup_factories.factories_officials import OfficialFactory

CLAIM_URL_NAME = "view-officials-selfservice-claim"
ADD_ASSIGNMENT_URL_NAME = "view-officials-selfservice-add-assignment"
UNASSIGN_URL_NAME = "view-officials-selfservice-unassign"
EXTERNAL_EDIT_URL_NAME = "view-officials-selfservice-external-edit"
EXTERNAL_DELETE_URL_NAME = "view-officials-selfservice-external-delete"
DFFL_DELETE_URL_NAME = "view-officials-selfservice-dffl-delete"
MULTI_ADD_URL_NAME = "view-officials-selfservice-external-multi-add"
MY_ASSIGNMENTS_URL_NAME = "view-officials-my-assignments-navigation"
LOGIN_URL_NAME = "view-officials-moodle-login"
SIGN_UP_LIST_URL_NAME = "view-officials-sign-up-list"
SEASON = datetime.today().year


def _staff_user():
    return DBSetup().create_new_user("staff", is_staff=True)


def _game(day=5):
    gameday = GamedayFactory(date=date(SEASON, 5, day), name="Spieltag Einsätze")
    return GameinfoFactory(gameday=gameday)


def _game_with_row(official=None, name="Max Mustermann", position="Referee", day=5):
    gameinfo = _game(day=day)
    row = GameOfficialFactory(
        gameinfo=gameinfo, official=official, name=name, position=position
    )
    return gameinfo, row


def _external_entry(official, association_abbr="AFCVHH", day="2026-05-24"):
    from gamedays.models import Association
    from officials.models import OfficialExternalGames

    association, _created = Association.objects.get_or_create(
        abbr=association_abbr, defaults={"name": association_abbr}
    )
    return OfficialExternalGames.objects.create(
        official=official,
        number_games=2,
        date=day,
        notification_date=day,
        position="Referee",
        association=association,
        halftime_duration=20,
        has_clockcontrol=True,
        is_international=False,
        reporter_name="Melder",
        comment="",
    )


def _external_form_data(**overrides):
    from gamedays.models import Association

    association = Association.objects.get(abbr="AFCVT")
    data = {
        "date": "2026-06-02",
        "number_games": "3",
        "position": "Side Judge",
        "association": str(association.pk),
        "halftime_duration": "25",
        "comment": "geändert",
    }
    data.update(overrides)
    return data


def _formset_data(rows, **overrides):
    from gamedays.models import Association

    association = Association.objects.get(abbr="AFCVT")
    data = {
        "form-TOTAL_FORMS": str(len(rows)),
        "form-INITIAL_FORMS": "0",
        "form-MIN_NUM_FORMS": "0",
        "form-MAX_NUM_FORMS": "1000",
    }
    for index, row in enumerate(rows):
        values = {
            "date": "2026-06-02",
            "number_games": "2",
            "position": "Referee",
            "association": str(association.pk),
            "halftime_duration": "20",
            "comment": "",
        }
        values.update(row)
        for field, value in values.items():
            data[f"form-{index}-{field}"] = value
    data.update(overrides)
    return data


def _request(method="get", path="/officials/einsaetze/", data=None, query=None):
    factory = RequestFactory()
    payload = query if method == "get" else data
    request = getattr(factory, method)(path, payload or {})
    request.session = {}
    request.user = AnonymousUser()
    return request


def _staff_request():
    request = _request()
    request.user = _staff_user()
    return request


class _Base(TestCase):
    def setUp(self):
        cache.clear()
        self.team = TeamFactory(name="Test Team")
        self.official = OfficialFactory(
            first_name="Max", last_name="Mustermann", team=self.team
        )
        self.other = OfficialFactory(
            first_name="Erika", last_name="Musterfrau", team=self.team
        )
        self.client = Client()
        # Warm the maintenance/site-configuration caches so a request's query
        # count does not depend on whether an earlier test happened to fill
        # them; the pins below then measure the view, not the middleware.
        cache.clear()
        self.client.get(reverse(SIGN_UP_LIST_URL_NAME))

    def login_moodle(self, official=None, client=None):
        client = client or self.client
        session = client.session
        session[MOODLE_LOGGED_IN_USER] = (official or self.official).pk
        session.save()
        return client


class TestPermissionPredicateBranches(_Base):
    """Pin every branch of the four predicates §2.5 freezes."""

    def test_can_edit_official_matrix(self):
        from officials.selfservice import can_edit_official

        assert can_edit_official(_staff_request(), self.other.pk) is True

        request = _request()
        request.session[MOODLE_LOGGED_IN_USER] = self.official.pk
        assert can_edit_official(request, self.official.pk) is True
        assert can_edit_official(request, self.other.pk) is False
        assert can_edit_official(_request(), self.official.pk) is False

    def test_name_matches_official_matrix(self):
        from officials.selfservice import name_matches_official

        assert name_matches_official(None, self.official) is False
        assert name_matches_official("", self.official) is False
        assert name_matches_official("max mustermann", self.official) is True
        assert name_matches_official("Mustermann, Max", self.official) is True
        assert name_matches_official("Mustermann", self.official) is True
        assert name_matches_official("Erika Musterfrau", self.official) is False
        # A name with no word characters has no tokens at all.
        assert name_matches_official("---", self.official) is False

    def test_official_name_in_typed_name_is_one_directional(self):
        from officials.selfservice import official_name_in_typed_name

        assert official_name_in_typed_name(None, self.official) is False
        assert official_name_in_typed_name("Max Mustermann", self.official) is True
        assert official_name_in_typed_name("Max", self.official) is False
        assert official_name_in_typed_name("Mustermann", self.official) is False
        assert official_name_in_typed_name("Max Mustermannsen", self.official) is False
        assert official_name_in_typed_name("---", self.official) is False

    def test_can_take_over_typed_name_matrix(self):
        from officials.selfservice import can_take_over_typed_name

        # Name does not contain the target's full name.
        assert can_take_over_typed_name("Max", self.official) is False
        # Free row: the target may take it.
        assert can_take_over_typed_name("Max Mustermann", self.official) is True
        # Row mapped to somebody the typed name also fits: keep it.
        schmidt = OfficialFactory(first_name="Max", last_name="Schmidt", team=self.team)
        assert (
            can_take_over_typed_name(
                "Max Mustermann-Schmidt", self.official, current_owner=schmidt
            )
            is False
        )
        # Row mapped to somebody the typed name does not fit: take it over.
        assert (
            can_take_over_typed_name(
                "Max Mustermann", self.official, current_owner=self.other
            )
            is True
        )

    def test_can_reclaim_official_matrix(self):
        from officials.selfservice import can_reclaim_official

        gameinfo, row = _game_with_row(official=self.other, name="Erika Musterfrau")

        assert can_reclaim_official(_staff_request(), row, self.official) is True

        moodle = _request()
        moodle.session[MOODLE_LOGGED_IN_USER] = self.official.pk
        assert can_reclaim_official(moodle, row, self.official) is False

        own_row = GameOfficialFactory(
            gameinfo=gameinfo, official=None, name="Max Mustermann"
        )
        assert can_reclaim_official(moodle, own_row, self.official) is True

    def test_tokens_splits_on_punctuation_and_underscore(self):
        from officials.selfservice import _tokens

        assert _tokens("Max_Mustermann, Jr.") == {"max", "mustermann", "jr"}
        assert _tokens(None) == set()
        assert _tokens("   ") == set()


class TestSafeNextTargets(_Base):
    """Pin the redirect-target matrix of ``safe_next``."""

    def _next(self, target, **kwargs):
        from officials.selfservice import safe_next

        request = _request(**kwargs)
        request.GET = request.GET.copy()
        if target is not None:
            request.GET["next"] = target
        return safe_next(request)

    def test_allows_officials_and_matchreport_paths(self):
        assert self._next("/officials/einsaetze/") == "/officials/einsaetze/"
        assert self._next("/matchreport/gameday/1/") == "/matchreport/gameday/1/"

    def test_rejects_absolute_protocol_relative_and_foreign_paths(self):
        fallback = reverse(SIGN_UP_LIST_URL_NAME)
        assert self._next("https://evil.example/") == fallback
        assert self._next("//evil.example/officials/") == fallback
        assert self._next("/admin/") == fallback
        assert self._next("") == fallback
        assert self._next(None) == fallback

    def test_rejects_sign_up_add_and_cancel_write_paths(self):
        fallback = reverse(SIGN_UP_LIST_URL_NAME)
        assert self._next("/officials/gameday/sign-up/7/add/") == fallback
        assert self._next("/officials/gameday/sign-up/7/cancel/") == fallback

    def test_post_next_wins_over_query_and_default_is_honoured(self):
        from officials.selfservice import safe_next

        request = _request(method="post", data={"next": "/officials/einsaetze/2/"})
        request.GET = request.GET.copy()
        request.GET["next"] = "/officials/ignored/"
        assert safe_next(request) == "/officials/einsaetze/2/"
        assert safe_next(_request(), default="/officials/custom/") == (
            "/officials/custom/"
        )

    def test_login_url_for_remembers_the_current_page(self):
        from officials.selfservice import login_url_for

        request = RequestFactory().get("/officials/einsaetze/?season=2024")
        request.user = AnonymousUser()
        url = login_url_for(request)
        assert url.startswith(reverse(LOGIN_URL_NAME) + "?")
        assert "next=%2Fofficials%2Feinsaetze%2F%3Fseason%3D2024" in url


class TestSelfServiceBanner(_Base):
    def test_missing_session_official_and_no_fallback_nameless(self):
        from officials.selfservice import selfservice_banner_context

        request = _request()
        request.session[MOODLE_LOGGED_IN_USER] = 999999
        context = selfservice_banner_context(request, official=None)

        assert context["moodle_official_id"] == 999999
        assert context["acting_name"] is None
        assert context["login_url"].startswith(reverse(LOGIN_URL_NAME) + "?")


class TestSeasonAndFormErrorHelpers(_Base):
    def test_season_from_get_post_and_malformed(self):
        from officials.selfservice import season_from_request

        assert season_from_request(_request(query={"season": "2024"})) == 2024
        assert season_from_request(
            _request(method="post", data={"season": "2023"})
        ) == (2023)
        assert season_from_request(_request(query={"season": "nope"})) == (
            datetime.today().year
        )
        assert season_from_request(_request()) == datetime.today().year

    def test_form_error_message_uses_the_label(self):
        from officials.selfservice import _form_error_message

        class _Form:
            fields = {"gameinfo": type("F", (), {"label": "Spiel"})()}
            errors = {"gameinfo": ["kaputt"]}

        assert _form_error_message(_Form()) == "Spiel: kaputt"

        class _Unknown:
            fields = {}
            errors = {"other": ["kaputt"]}

        assert _form_error_message(_Unknown()) == "other: kaputt"

        class _Empty:
            fields = {}
            errors = {}

        assert _form_error_message(_Empty()) == "Bitte Eingaben prüfen."


class TestOfficialsListCacheInvalidation(_Base):
    """R4-3: a crew write bumps the shared list-cache version on every path."""

    def version(self):
        from officials.views import GAME_OFFICIALS_LIST_CACHE_VERSION

        return caches["snapshot"].get(GAME_OFFICIALS_LIST_CACHE_VERSION, 0)

    # query-assertion-exempt: cache state only; the view budgets are pinned in TestWriteViewQueryCounts
    def test_a_gameofficial_save_bumps_the_version(self):
        before = self.version()
        _game_with_row(official=self.official)
        assert self.version() > before

    # query-assertion-exempt: cache state only; the view budgets are pinned in TestWriteViewQueryCounts
    def test_a_claim_bumps_the_version(self):
        _gameinfo, row = _game_with_row()
        self.login_moodle()
        before = self.version()
        assert (
            self.client.post(reverse(CLAIM_URL_NAME, kwargs={"pk": row.pk})).status_code
            == 302
        )
        assert self.version() > before

    # query-assertion-exempt: cache state only; the view budgets are pinned in TestWriteViewQueryCounts
    def test_an_unassign_bumps_the_version(self):
        _gameinfo, row = _game_with_row(official=self.official)
        staff = Client()
        staff.force_login(_staff_user())
        before = self.version()
        assert (
            staff.post(reverse(UNASSIGN_URL_NAME, kwargs={"pk": row.pk})).status_code
            == 302
        )
        assert self.version() > before

    # query-assertion-exempt: cache state only; the view budgets are pinned in TestWriteViewQueryCounts
    def test_a_dffl_delete_bumps_the_version(self):
        _gameinfo, row = _game_with_row(official=self.official)
        self.login_moodle()
        before = self.version()
        assert (
            self.client.post(
                reverse(DFFL_DELETE_URL_NAME, kwargs={"pk": row.pk})
            ).status_code
            == 302
        )
        assert self.version() > before


class TestWriteViewQueryCounts(_Base):
    """Pin the query count of each write view's GET and POST."""

    def test_claim_get_query_count(self):
        _gameinfo, row = _game_with_row()
        self.login_moodle()
        # - the rollout rows: a Moodle-only referee holds no grant (R3-6)
        with self.assertNumQueries(10):
            response = self.client.get(reverse(CLAIM_URL_NAME, kwargs={"pk": row.pk}))
        assert response.status_code == 200

    def test_claim_post_query_count(self):
        _gameinfo, row = _game_with_row()
        self.login_moodle()
        # - the rollout rows: a Moodle-only referee holds no grant (R3-6)
        with self.assertNumQueries(6):
            response = self.client.post(reverse(CLAIM_URL_NAME, kwargs={"pk": row.pk}))
        assert response.status_code == 302
        row.refresh_from_db()
        assert row.official == self.official

    def test_add_assignment_get_query_count(self):
        self.login_moodle()
        # - the rollout rows: a Moodle-only referee holds no grant (R3-6)
        with self.assertNumQueries(4):
            response = self.client.get(reverse(ADD_ASSIGNMENT_URL_NAME))
        assert response.status_code == 200

    def test_add_assignment_post_query_count(self):
        gameinfo = _game()
        self.login_moodle()
        data = {
            "gameday": str(gameinfo.gameday_id),
            "gameinfo": str(gameinfo.pk),
            "position": "Referee",
        }
        # - the rollout rows: a Moodle-only referee holds no grant (R3-6)
        with self.assertNumQueries(14):
            response = self.client.post(reverse(ADD_ASSIGNMENT_URL_NAME), data)
        assert response.status_code == 302

    def test_unassign_get_query_count(self):
        _gameinfo, row = _game_with_row(official=self.official)
        staff = Client()
        staff.force_login(_staff_user())
        with self.assertNumQueries(10):
            response = staff.get(reverse(UNASSIGN_URL_NAME, kwargs={"pk": row.pk}))
        assert response.status_code == 200

    def test_unassign_post_query_count(self):
        _gameinfo, row = _game_with_row(official=self.official)
        staff = Client()
        staff.force_login(_staff_user())
        with self.assertNumQueries(7):
            response = staff.post(reverse(UNASSIGN_URL_NAME, kwargs={"pk": row.pk}))
        assert response.status_code == 302
        row.refresh_from_db()
        assert row.official is None

    def test_external_edit_get_query_count(self):
        DbSetupOfficials.create_production_associations()
        entry = _external_entry(self.official)
        self.login_moodle()
        # - the rollout rows: a Moodle-only referee holds no grant (R3-6)
        with self.assertNumQueries(5):
            response = self.client.get(
                reverse(EXTERNAL_EDIT_URL_NAME, kwargs={"pk": entry.pk})
            )
        assert response.status_code == 200

    def test_external_edit_post_query_count(self):
        DbSetupOfficials.create_production_associations()
        entry = _external_entry(self.official)
        self.login_moodle()
        # - the rollout rows: a Moodle-only referee holds no grant (R3-6)
        with self.assertNumQueries(7):
            response = self.client.post(
                reverse(EXTERNAL_EDIT_URL_NAME, kwargs={"pk": entry.pk}),
                _external_form_data(),
            )
        assert response.status_code == 302

    def test_external_delete_get_query_count(self):
        DbSetupOfficials.create_production_associations()
        entry = _external_entry(self.official)
        self.login_moodle()
        # - the rollout rows: a Moodle-only referee holds no grant (R3-6)
        with self.assertNumQueries(4):
            response = self.client.get(
                reverse(EXTERNAL_DELETE_URL_NAME, kwargs={"pk": entry.pk})
            )
        assert response.status_code == 200

    def test_external_delete_post_query_count(self):
        DbSetupOfficials.create_production_associations()
        entry = _external_entry(self.official)
        self.login_moodle()
        # - the rollout rows: a Moodle-only referee holds no grant (R3-6)
        with self.assertNumQueries(4):
            response = self.client.post(
                reverse(EXTERNAL_DELETE_URL_NAME, kwargs={"pk": entry.pk})
            )
        assert response.status_code == 302

    def test_dffl_delete_get_query_count(self):
        _gameinfo, row = _game_with_row(official=self.official)
        self.login_moodle()
        # - the rollout rows: a Moodle-only referee holds no grant (R3-6)
        with self.assertNumQueries(6):
            response = self.client.get(
                reverse(DFFL_DELETE_URL_NAME, kwargs={"pk": row.pk})
            )
        assert response.status_code == 200

    def test_dffl_delete_post_query_count(self):
        _gameinfo, row = _game_with_row(official=self.official)
        self.login_moodle()
        # - the rollout rows: a Moodle-only referee holds no grant (R3-6)
        with self.assertNumQueries(4):
            response = self.client.post(
                reverse(DFFL_DELETE_URL_NAME, kwargs={"pk": row.pk})
            )
        assert response.status_code == 302
        row.refresh_from_db()
        assert row.official is None

    def test_multi_add_get_query_count(self):
        DbSetupOfficials.create_production_associations()
        self.login_moodle()
        # - the rollout rows: a Moodle-only referee holds no grant (R3-6)
        with self.assertNumQueries(4):
            response = self.client.get(reverse(MULTI_ADD_URL_NAME))
        assert response.status_code == 200

    def test_multi_add_post_query_count(self):
        DbSetupOfficials.create_production_associations()
        self.login_moodle()
        # - the rollout rows: a Moodle-only referee holds no grant (R3-6)
        with self.assertNumQueries(10):
            response = self.client.post(
                reverse(MULTI_ADD_URL_NAME), _formset_data([{}])
            )
        assert response.status_code == 302

    def test_my_assignments_redirects_to_own_gamelist(self):
        self.login_moodle()
        # - the rollout rows: a Moodle-only referee holds no grant (R3-6)
        with self.assertNumQueries(2):
            response = self.client.get(reverse(MY_ASSIGNMENTS_URL_NAME))
        assert response.status_code == 302
        assert response.url == reverse(
            "view-officials-profile-gamelist",
            kwargs={"pk": self.official.pk, "season": SEASON},
        )

    def test_my_assignments_sends_staff_without_session_to_login(self):
        staff = Client()
        staff.force_login(_staff_user())

        with self.assertNumQueries(3):
            response = staff.get(reverse(MY_ASSIGNMENTS_URL_NAME))

        assert response.status_code == 302
        assert response.url.startswith(reverse(LOGIN_URL_NAME) + "?")

    def test_multi_add_rejects_an_all_empty_submission(self):
        DbSetupOfficials.create_production_associations()
        self.login_moodle()
        data = {
            "form-TOTAL_FORMS": "1",
            "form-INITIAL_FORMS": "0",
            "form-MIN_NUM_FORMS": "0",
            "form-MAX_NUM_FORMS": "1000",
            "form-0-date": "",
            "form-0-number_games": "",
            "form-0-position": "",
            "form-0-association": "",
            "form-0-halftime_duration": "",
            "form-0-comment": "",
        }

        # - the rollout rows: a Moodle-only referee holds no grant (R3-6)
        with self.assertNumQueries(4):
            response = self.client.post(reverse(MULTI_ADD_URL_NAME), data)

        assert response.status_code == 200
        assert "mindestens eine Zeile" in response.content.decode()

"""gamedays renders German by default and English from its catalog.

The de catalog carries the wording the UI shows today, so the German
assertions below are the visible text; the English ones prove the en catalog
is filled for the same keys.
"""

import json

from django.contrib.auth.models import User
from django.core.cache import cache
from django.http import QueryDict
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import translation
from django.utils.translation import gettext

from gamedays.api.write_guards import GAME_FINISHED_DETAIL
from gamedays.constants import (
    LEAGUE_GAMEDAY_CREATE,
    LEAGUE_GAMEDAY_LIST,
    LEAGUE_GAMEDAY_UPDATE,
)
from gamedays.forms import GamedayForm, GamedayFormatForm, GameinfoForm, SeasonForm
from gamedays.menu import GamedaysMenu, GamedaysMenuAdmin
from gamedays.models import Gameresult, Gameinfo, Person
from gamedays.tests.setup_factories.db_setup import DBSetup
from gamedays.tests.setup_factories.factories import GamedayFactory
from gamedays.views import (
    GamedayCreateView,
    GamedayGameDetailView,
    GamedayUpdateView,
)
from league_manager.constants import (
    MAINTENANCE_CONFIG_CACHE_KEY,
    MAINTENANCE_CONFIG_CACHE_TTL,
    MAINTENANCE_SCOPE_OFF,
)


def _season_form_error(name):
    form = SeasonForm(data={"name": name})
    assert not form.is_valid()
    return str(form.errors)


class GamedaysCatalogRenderTest(SimpleTestCase):
    def test_menu_labels_follow_the_active_language(self):
        with translation.override("de"):
            assert GamedaysMenu.get_name() == "Spieltage"
            assert GamedaysMenuAdmin.get_name() == "Orga"
        with translation.override("en"):
            assert GamedaysMenu.get_name() == "Gamedays"
            assert GamedaysMenuAdmin.get_name() == "Organisation"

    def test_form_label_follows_the_active_language(self):
        with translation.override("de"):
            assert str(GamedayForm.base_fields["address"].label) == "Adresse"
        with translation.override("en"):
            assert str(GamedayForm.base_fields["address"].label) == "Address"

    def test_form_validation_errors_follow_the_active_language(self):
        with translation.override("de"):
            assert "Bitte einen Namen für die Saison angeben." in _season_form_error(
                "  "
            )
            assert (
                "Aus diesem Namen lässt sich kein Kürzel erzeugen. Bitte "
                "Buchstaben oder Zahlen verwenden." in _season_form_error("!!!")
            )
        with translation.override("en"):
            assert "Please enter a name for the season." in _season_form_error("  ")
            assert (
                "No slug can be generated from this name. Please use letters or numbers."
                in _season_form_error("!!!")
            )

    def test_model_choice_label_follows_the_active_language(self):
        sex_labels = dict(Person.SEX_CHOICES)
        with translation.override("de"):
            assert str(sex_labels[Person.FEMALE]) == "Weiblich"
        with translation.override("en"):
            assert str(sex_labels[Person.FEMALE]) == "Female"

    def test_api_detail_follows_the_active_language(self):
        with translation.override("de"):
            assert str(GAME_FINISHED_DETAIL) == "Dieses Spiel ist beendet."
        with translation.override("en"):
            assert str(GAME_FINISHED_DETAIL) == "This game is finished."

    def test_gameinfo_placeholder_for_empty_and_filled_choices(self):
        form = GameinfoForm()
        with translation.override("de"):
            assert str(form._add_placeholder([])[0][1]) == "Bitte auswählen"
        with translation.override("en"):
            assert str(form._add_placeholder([])[0][1]) == "Please select"
        assert form._add_placeholder([("1", "Feld 1")]) == [("1", "Feld 1")]
        assert form._add_placeholder([("1", "Feld 1"), ("2", "Feld 2")])[1:] == [
            ("1", "Feld 1"),
            ("2", "Feld 2"),
        ]

    def test_format_form_keeps_working_without_a_posted_selection(self):
        form = GamedayFormatForm(data=QueryDict(), needed_teams=0)

        assert not form.is_valid()

    def test_season_rollover_summary_keeps_its_named_placeholders(self):
        values = {"created": 2, "skipped": 0, "source": "2025/2026"}
        with translation.override("de"):
            assert (
                gettext("gamedays.season.copy_summary") % values
                == "2 Zuordnung(en) übernommen, 0 übersprungen. (aus 2025/2026)"
            )
        with translation.override("en"):
            assert (
                gettext("gamedays.season.copy_summary") % values
                == "2 assignment(s) adopted, 0 skipped. (from 2025/2026)"
            )


@override_settings(LANGUAGES=[("de", "Deutsch"), ("en", "English")])
class GamedayListPageI18nTest(TestCase):
    """One full page render in both languages: the menu in the header is the
    translated text the list page carries today (the templates are a later
    phase)."""

    def test_the_list_page_renders_in_the_requested_language(self):
        DBSetup().create_empty_gameday()
        url = reverse(LEAGUE_GAMEDAY_LIST)

        cache.clear()
        with self.assertNumQueries(7):
            german = self.client.get(url)
        cache.clear()
        with self.assertNumQueries(7):
            english = self.client.get(url, HTTP_ACCEPT_LANGUAGE="en")

        assert "Spieltage" in german.content.decode()
        assert "Gamedays" in english.content.decode()


@override_settings(LANGUAGES=[("de", "Deutsch"), ("en", "English")])
class GamedayFormPageI18nTest(TestCase):
    def setUp(self):
        DBSetup().create_empty_gameday()
        self.user = User.objects.first()
        self.client.force_login(self.user)

    def _pin_request_path_caches(self):
        cache.set("db_connection_status", True, 10)
        cache.set(
            MAINTENANCE_CONFIG_CACHE_KEY,
            {"scope": MAINTENANCE_SCOPE_OFF, "patterns": []},
            MAINTENANCE_CONFIG_CACHE_TTL,
        )

    def test_the_create_form_re_renders_its_labels_in_both_languages(self):
        self._pin_request_path_caches()
        url = reverse(LEAGUE_GAMEDAY_CREATE)

        with self.assertNumQueries(8):
            german = self.client.post(url, data={})
        with self.assertNumQueries(8):
            english = self.client.post(url, data={}, HTTP_ACCEPT_LANGUAGE="en")

        assert german.status_code == 200
        assert english.status_code == 200
        assert "Adresse" in german.content.decode()
        assert "Address" in english.content.decode()

    def test_create_context_builds_the_formset_from_a_posted_request(self):
        view = GamedayCreateView()
        view.request = RequestFactory().post("/")
        view.request.user = self.user
        view.object = None
        view.kwargs = {}

        with self.assertNumQueries(1):
            context = view.get_context_data()

        assert context["url_formset"].is_bound

    def test_update_context_builds_the_formset_from_a_posted_request(self):
        gameday = GamedayFactory()
        view = GamedayUpdateView()
        view.request = RequestFactory().post("/")
        view.request.user = self.user
        view.object = gameday
        view.kwargs = {"pk": gameday.pk}

        # 2 = the season lookup + the notice form loading the gameday's notice
        with self.assertNumQueries(2):
            context = view.get_context_data()

        assert context["url_formset"].instance == gameday

    def test_the_update_form_re_renders_its_labels_in_both_languages(self):
        gameday = GamedayFactory(address="some address")
        self._pin_request_path_caches()
        url = reverse(LEAGUE_GAMEDAY_UPDATE, kwargs={"pk": gameday.pk})

        # 11 = the update page + the notice form's gameday notice lookup + the
        # venue select choices of the gameday form (#3245)
        with self.assertNumQueries(11):
            german = self.client.post(url, data={})
        with self.assertNumQueries(11):
            english = self.client.post(url, data={}, HTTP_ACCEPT_LANGUAGE="en")

        assert german.status_code == 200
        assert english.status_code == 200
        assert "Adresse" in german.content.decode()
        assert "Address" in english.content.decode()


class SportsEventJsonLdTest(TestCase):
    def test_a_result_without_a_team_and_a_gameday_with_an_address(self):
        gameinfo = DBSetup().create_teamlog_home_and_away()
        gameday = gameinfo.gameday
        gameday.address = "Sportplatz 1"
        gameday.save()
        Gameresult.objects.create(gameinfo=gameinfo, team=None, isHome=True)
        gameinfo = Gameinfo.objects.select_related("gameday__league").get(
            pk=gameinfo.pk
        )

        view = GamedayGameDetailView()
        view.request = RequestFactory().get("/")
        with self.assertNumQueries(1):
            payload = json.loads(
                view._build_sports_event_ld(
                    gameinfo, {"home_team": "Home", "away_team": "Away"}
                )
            )

        assert payload["location"]["address"] == "Sportplatz 1"

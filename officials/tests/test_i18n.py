"""The officials backend renders German by default and English from its catalog.

The de catalog carries the wording the UI shows today, so the German
assertions below are the visible text; the English ones prove the en catalog
is filled for the same keys.
"""

import time
from datetime import date
from unittest.mock import patch

import pytest

from django.core.files.uploadedfile import SimpleUploadedFile
from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase, TestCase
from django.utils import translation
from django.utils.translation import ngettext

from gamedays.models import Association
from gamedays.tests.setup_factories.factories import TeamFactory
from officials.forms import (
    AddExternalGameOfficialEntryForm,
    GameOfficialImportUploadForm,
    MoodleLoginForm,
)
from officials.forms_selfservice import _game_label
from officials.models import OfficialExternalGames
from officials.service.association_resolution import (
    UnknownAssociationError,
    resolve_association,
)
from officials.service.game_official_entries import ExternalGameOfficialEntry
from officials.service.game_official_import import (
    _build_external_suggestion,
    _build_internal_fix_suggestion,
    _to_int,
)
from officials.service.moodle.moodle_api import ApiCourse, ApiExams, MoodleApi
from officials.service.moodle.moodle_service import MoodleService
from officials.tests.setup_factories.db_setup_officials import DbSetupOfficials
from officials.tests.setup_factories.factories_officials import OfficialFactory


class _Result:
    def __init__(self, description, is_home):
        self.team = type("Team", (), {"description": description})()
        self.isHome = is_home


class _Game:
    pk = 7

    def __init__(self, results):
        self.gameresult_set = type("Results", (), {"all": lambda _self: results})()


class OfficialsCatalogRenderTest(SimpleTestCase):
    def test_moodle_login_form_labels_render_in_both_languages(self):
        form = MoodleLoginForm()

        with translation.override("de"):
            assert str(form["username"].label) == "Benutzername"
            assert str(form["password"].label) == "Passwort"
            assert str(form["remember_me"].label) == "Angemeldet bleiben"

        with translation.override("en"):
            assert str(form["username"].label) == "Username"
            assert str(form["password"].label) == "Password"
            assert str(form["remember_me"].label) == "Stay signed in"

    def test_import_upload_validation_message_renders_in_both_languages(self):
        def first_file_error():
            upload = SimpleUploadedFile("entries.txt", b"x")
            form = GameOfficialImportUploadForm(files={"file": upload})
            assert not form.is_valid()
            return form.errors["file"][0]

        with translation.override("de"):
            assert first_file_error() == (
                "Nicht unterstütztes Dateiformat - bitte eine .csv- oder "
                ".xlsx-Datei hochladen."
            )

        with translation.override("en"):
            assert first_file_error() == (
                "Unsupported file format - please upload a .csv or .xlsx file."
            )

    def test_plural_entries_use_one_and_other(self):
        one = "officials.external.entries_saved_one"
        other = "officials.external.entries_saved_other"

        with translation.override("de"):
            assert ngettext(one, other, 1) % {"count": 1} == "1 Eintrag gespeichert."
            assert ngettext(one, other, 2) % {"count": 2} == "2 Einträge gespeichert."

        with translation.override("en"):
            assert ngettext(one, other, 1) % {"count": 1} == "1 entry saved."
            assert ngettext(one, other, 2) % {"count": 2} == "2 entries saved."

    def test_game_option_label_prefers_team_names(self):
        game = _Game([_Result("Heimteam", True), _Result("Gastteam", False)])

        assert _game_label(game) == "Heimteam vs Gastteam (#7)"

    def test_game_option_label_falls_back_to_a_translated_id(self):
        game = _Game([])

        with translation.override("de"):
            assert _game_label(game) == "Spiel #7"

        with translation.override("en"):
            assert _game_label(game) == "Game #7"


class AssociationResolutionFallbackTest(TestCase):
    def test_alias_without_its_target_row_falls_through_to_the_name_lookup(self):
        """An alias target row missing in a deployment is not an error by itself:
        the value continues through the name lookup (two queries, no rows)."""
        with self.assertNumQueries(3), pytest.raises(UnknownAssociationError):
            resolve_association("Spielverbund Nord")


class ImportHelperMessagesTest(SimpleTestCase):
    """The message helpers the import views render, without a database."""

    def test_to_int_empty_value_appends_the_missing_field_error(self):
        errors = []

        assert _to_int("", "Spiel-ID", errors) is None
        assert errors == ["Spiel-ID fehlt."]

    def test_external_suggestion_without_official_id_skips_the_lookup(self):
        parsed = {
            "row_number": 2,
            "errors": [],
            "official_id": None,
            "association": "",
            "date": date(2026, 5, 1),
            "position": "Referee",
            "number_games": 1,
            "halftime_duration": 20,
            "has_clockcontrol": False,
            "is_international": False,
            "reporter_name": "",
            "notification_date": None,
            "comment": "",
        }

        suggestion = _build_external_suggestion(parsed, {}, set(), {})

        assert suggestion.official_display == ""

    def test_internal_fix_suggestion_without_official_or_game(self):
        parsed = {
            "row_number": 3,
            "errors": [],
            "official_id": None,
            "gameinfo_id": None,
            "position": "",
        }

        suggestion = _build_internal_fix_suggestion(parsed, {}, {})

        assert suggestion.official_display == ""
        assert suggestion.action == "create"


class MoodleCourseWithoutExamsTest(SimpleTestCase):
    @patch.object(MoodleApi, "get_exams_for_course")
    def test_course_without_exams_reports_the_skip_reason(self, exams_mock):
        exams_mock.return_value = ApiExams({"quizzes": [], "warnings": []})
        course = ApiCourse(
            {
                "id": 15,
                "categoryid": 2,
                "enddate": time.time(),
                "fullname": "course without exams",
            }
        )

        result, _formatted_time = (
            MoodleService().get_participants_from_course_with_time_measure(course)
        )

        team_name_set, missed_official, officials, skip_reason = result
        assert team_name_set == set()
        assert missed_official == []
        assert officials == []
        assert skip_reason == (
            "Kurs hat kein Quiz (oder keine Ergebnisse im Quiz) mit Namen "
            "'Lizenzprüfung' oder 'Exam'."
        )


class ExternalEntriesHelpTextTest(SimpleTestCase):
    def test_help_text_follows_the_active_language(self):
        field = AddExternalGameOfficialEntryForm().fields["entries"]

        with translation.override("de"):
            german = str(field.help_text)
        with translation.override("en"):
            english = str(field.help_text)

        assert german != english
        assert "Einträge in der folgenden Reihenfolge" in german
        assert "Entries in the following order" in english


class ExternalEntrySuccessMessageTest(TestCase):
    def test_message_renders_in_both_languages(self):
        DbSetupOfficials().create_production_associations()
        team = TeamFactory(name="Test Team")
        official = OfficialFactory(first_name="Max", last_name="Mustermann", team=team)
        association = Association.objects.get(abbr="AFCVT")

        def save_message():
            entry = ExternalGameOfficialEntry(
                official_id=official.pk,
                number_games=2,
                date="2024-05-01",
                position="Referee",
                association=association,
                halftime_duration=20,
            )
            return entry.save()

        with translation.override("de"):
            with self.assertNumQueries(2):
                german = save_message()
        with translation.override("en"):
            with self.assertNumQueries(2):
                english = save_message()

        assert german.endswith("Anzahl Spiele 2: Max Mustermann als Referee")
        assert english.endswith("number of games 2: Max Mustermann as Referee")
        assert OfficialExternalGames.objects.count() == 2


class OfficialsTemplateCatalogTest(SimpleTestCase):
    """Representative templates render German by default and English from the catalog."""

    def render(self, template_name, context):
        return render_to_string(
            template_name, context, request=RequestFactory().get("/")
        )

    def test_moodle_login_template_renders_in_both_languages(self):
        form = MoodleLoginForm()

        with translation.override("de"):
            german = self.render("officials/signup/moodle_login.html", {"form": form})
        with translation.override("en"):
            english = self.render("officials/signup/moodle_login.html", {"form": form})

        assert "Anmelden" in german
        assert "Passwort vergessen?" in german
        assert "Sign in" in english
        assert "Forgot password?" in english
        assert "Anmelden" not in english

    def test_statistics_table_template_renders_in_both_languages(self):
        context = {"officials_list": [], "table_id": "test", "season": 2026}

        with translation.override("de"):
            german = self.render("officials/_statistics_table.html", context)
        with translation.override("en"):
            english = self.render("officials/_statistics_table.html", context)

        assert "Gesamt" in german and "Spieltage" in german
        assert "Total" in english and "Gamedays" in english

    def test_import_upload_template_renders_its_js_strings_in_both_languages(self):
        from officials.import_views import _import_upload_i18n

        with translation.override("de"):
            german = self.render(
                "officials/gameofficial_import_upload.html",
                {
                    "form": GameOfficialImportUploadForm(),
                    "i18n_strings": _import_upload_i18n(),
                },
            )
        with translation.override("en"):
            english = self.render(
                "officials/gameofficial_import_upload.html",
                {
                    "form": GameOfficialImportUploadForm(),
                    "i18n_strings": _import_upload_i18n(),
                },
            )

        assert "Hochladen" in german
        assert '"statusNew": "Neu"' in german
        assert "Upload" in english
        assert '"statusNew": "New"' in english

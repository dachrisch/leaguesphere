"""German and English rendering of the teammanager templates.

The German text is the wording the pages show today; the English assertions
prove the en catalog has a filled entry instead of falling back to the key.
"""

from django.contrib.auth.models import AnonymousUser
from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase
from django.utils import translation


def _request():
    request = RequestFactory().get("/teammanager/")
    request.user = AnonymousUser()
    return request


def _render(template_name, language, context=None):
    with translation.override(language):
        return render_to_string(template_name, context or {}, request=_request())


class TeammanagerTemplateCatalogTest(SimpleTestCase):
    def test_upload_csv_page_renders_in_both_languages(self):
        german = _render("uploadplayerscsv.html", "de")
        english = _render("uploadplayerscsv.html", "en")

        assert "Upload a file" in german
        assert "Only accepts CSV files" in german
        assert "CSV file should look like this:" in german
        assert "Player 1" in german

        assert "Upload a file" in english
        assert "Only CSV files are accepted" in english
        assert "The CSV file should look like this:" in english
        assert "Player 1" in english

        assert "teammanager.upload_csv" not in german + english

    def test_show_teams_page_renders_in_both_languages(self):
        german = _render("showTeams.html", "de", {"teams": []})
        english = _render("showTeams.html", "en", {"teams": []})

        assert "Ort" in german
        assert "add +" in german

        assert "Location" in english
        assert "Ort" not in english
        assert "add +" in english
        assert "teammanager.show_teams" not in german + english

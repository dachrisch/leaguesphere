"""German and English rendering of the teammanager templates.

The German text is the wording the pages show today; the English assertions
prove the en catalog has a filled entry instead of falling back to the key.
"""

from types import SimpleNamespace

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

        assert "Datei hochladen" in german
        assert "Nur CSV-Dateien werden akzeptiert" in german
        assert "Die CSV-Datei sollte so aussehen:" in german
        assert "Spieler 1" in german

        assert "Upload a file" in english
        assert "Only CSV files are accepted" in english
        assert "The CSV file should look like this:" in english
        assert "Player 1" in english

        assert "teammanager.upload_csv" not in german + english

    def test_show_teams_page_renders_in_both_languages(self):
        context = {"teams": [], "can_add_team": True}
        german = _render("showTeams.html", "de", context)
        english = _render("showTeams.html", "en", context)

        assert "Teams verwalten" in german
        assert "Wähle ein Team aus" in german
        assert "Ort" in german
        assert "Hinzufügen +" in german

        assert "Manage teams" in english
        assert "Choose a team" in english
        assert "Location" in english
        assert "Ort" not in english
        assert "add +" in english
        assert "teammanager.show_teams" not in german + english

    def test_show_teams_hides_the_add_button_without_superuser_rights(self):
        german = _render("showTeams.html", "de", {"teams": [], "can_add_team": False})
        german_with_button = _render(
            "showTeams.html", "de", {"teams": [], "can_add_team": True}
        )

        assert "Hinzufügen +" not in german
        assert "Hinzufügen +" in german_with_button

    def test_club_detail_page_renders_in_both_languages(self):
        context = {
            "club": SimpleNamespace(
                slug="demo",
                name="Demo",
                logo=None,
                association=None,
                homepage="",
                email="",
                facebook="",
                instagram="",
                youtube="",
            ),
            "club_teams": [],
            "destination_teams": [],
            "club_address_lines": [],
            "venue_address_lines": [],
            "club_season": None,
            "team_entries": [],
            "category_rows": [],
            "metrics": {
                "referees": 0,
                "players": 0,
                "gamedays_hosted": 0,
                "games_played": 0,
            },
        }
        german = _render("club_detail.html", "de", context)
        english = _render("club_detail.html", "en", context)

        assert "Kennzahlen" in german
        assert "Offizielle" in german
        assert "Noch keine Teams" in german

        assert "Key figures" in english
        assert "Officials" in english
        assert "No teams yet" in english

        assert "teammanager.club_detail" not in german + english

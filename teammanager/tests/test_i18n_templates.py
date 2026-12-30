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
    def test_team_overview_renders_in_both_languages(self):
        context = {
            "groups": [],
            "group_by": "club",
            "group_options": [
                {"key": "league", "label": "Liga", "active": False},
                {"key": "club", "label": "Verein", "active": True},
            ],
        }
        german = _render("team_overview.html", "de", context)
        english = _render("team_overview.html", "en", context)

        assert "Meine Teams" in german
        assert "Gruppieren nach" in german
        assert "Dir sind noch keine Teams" in german

        assert "My teams" in english
        assert "Group by" in english
        assert "No teams or clubs" in english
        assert "teammanager.overview." not in german + english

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

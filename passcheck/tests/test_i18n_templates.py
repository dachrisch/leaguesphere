"""German and English rendering of the passcheck templates.

The German text is the wording the pages show today; the English assertions
prove the en catalog has a filled entry instead of falling back to the key.
"""

from django.contrib.auth.models import AnonymousUser
from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase
from django.utils import translation

from passcheck.views import PasscheckView


def _request():
    request = RequestFactory().get("/passcheck/")
    request.user = AnonymousUser()
    return request


class PasscheckTemplateCatalogTest(SimpleTestCase):
    def test_team_not_existent_page_renders_in_both_languages(self):
        with translation.override("de"):
            german = render_to_string(
                "passcheck/team-not-existent.html", request=_request()
            )
        with translation.override("en"):
            english = render_to_string(
                "passcheck/team-not-existent.html", request=_request()
            )

        assert "Zu deinem Account gibt es kein passendes Team." in german
        assert "dass dein Team noch erstellt werden muss." in german
        assert "There is no matching team for your account." in english
        assert "passcheck.team_not_existent" not in german + english

    def test_index_context_carries_the_translated_script_string(self):
        view = PasscheckView()
        view.request = _request()
        view.kwargs = {}

        with translation.override("de"):
            german = view.get_context_data()["i18n_strings"]["leaveConfirmation"]
        with translation.override("en"):
            english = view.get_context_data()["i18n_strings"]["leaveConfirmation"]

        assert german == (
            "Möchtest du diese Seite wirklich verlassen? Deine Änderungen "
            "werden möglicherweise nicht gespeichert."
        )
        assert english == (
            "Are you sure you want to leave this page? Your changes may not be saved."
        )

    def test_index_renders_title_noscript_and_the_json_script_strings(self):
        context = {"i18n_strings": {"leaveConfirmation": "Confirm please."}}

        with translation.override("de"):
            german = render_to_string(
                "passcheck/index.html", context, request=_request()
            )
        with translation.override("en"):
            english = render_to_string(
                "passcheck/index.html", context, request=_request()
            )

        assert "<title>LeagueSphere - Passcheck</title>" in german
        assert "<title>LeagueSphere - Passcheck</title>" in english
        assert "Bitte aktiviere JavaScript, um diese App zu nutzen." in german
        assert "i18n-strings" in german
        assert '"leaveConfirmation": "Confirm please."' in german
        assert "i18nStrings.leaveConfirmation" in german
        assert "passcheck.index" not in german + english

    def test_index_loads_the_brand_theme_between_bootstrap_and_its_own_css(self):
        html = render_to_string("passcheck/index.html", {}, request=_request())

        bootstrap, theme, own = (
            html.index(sheet)
            for sheet in (
                "bootstrap.min.css",
                "league_manager/css/brand.css",
                "passcheck/css/passcheck.css",
            )
        )
        assert bootstrap < theme < own

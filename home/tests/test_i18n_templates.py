"""German and English rendering of the home templates.

The German text is the wording the page shows today; the English assertions
prove the en catalog has a filled entry instead of falling back to the key.
"""

from django.contrib.auth.models import AnonymousUser
from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase
from django.utils import translation

INFO_CARD = {
    "severity": "info",
    "title": "Title",
    "summary": "Summary",
}


def _request():
    request = RequestFactory().get("/home/")
    request.user = AnonymousUser()
    return request


class HomeTemplateCatalogTest(SimpleTestCase):
    def test_sections_nav_label_renders_in_both_languages(self):
        context = {
            "avatar": {"kind": "initials", "initials": "AB"},
            "heading": "Heading",
            "role_text": "Role",
            "cards": [INFO_CARD],
            "sections": [{"url": "/gamedays/", "icon": "bi-calendar", "label": "X"}],
        }

        with translation.override("de"):
            german = render_to_string("home/home.html", context, request=_request())
        with translation.override("en"):
            english = render_to_string("home/home.html", context, request=_request())

        assert 'aria-label="Weitere Bereiche"' in german
        assert 'aria-label="More sections"' in english
        assert "home.nav.more_sections" not in german + english

    def test_welcome_league_links_switch_context_for_members(self):
        from unittest import mock

        from django.contrib.auth.models import User
        from django.middleware.csrf import get_token
        from django.test import override_settings

        request = RequestFactory().get("/home/")
        request.user = User(username="league-admin")
        links = [
            {
                "name": "Alpha",
                "slug": "a",
                "dashboard_url": "/gamedays/gamedays/2030/A/",
            },
            {
                "name": "Beta",
                "slug": "b",
                "dashboard_url": "/gamedays/gamedays/2030/B/",
            },
        ]
        context = {"league_links": links, "csrf_token": get_token(request)}
        with (
            override_settings(AUTHZ_CONTEXT=True),
            mock.patch(
                "access.templatetags.league_switch.actor_for",
                return_value=(object(), None),
            ),
            mock.patch(
                "access.templatetags.league_switch.member_leagues",
                return_value=({1: ("a", "Alpha")}, None),
            ),
        ):
            html = render_to_string(
                "home/partials/league_links.html", context, request=request
            )
        assert 'action="/access/switch-league/"' in html
        assert 'name="league" type="hidden" value="a"' in html
        assert 'name="next" type="hidden" value="/gamedays/gamedays/2030/A/"' in html
        assert 'href="/gamedays/gamedays/2030/B/"' in html
        assert 'name="league" type="hidden" value="b"' not in html

    def test_welcome_league_links_are_plain_links_when_switching_is_off(self):
        from django.middleware.csrf import get_token

        request = _request()
        links = [
            {
                "name": "Alpha",
                "slug": "a",
                "dashboard_url": "/gamedays/gamedays/2030/A/",
            }
        ]
        html = render_to_string(
            "home/partials/league_links.html",
            {"league_links": links, "csrf_token": get_token(request)},
            request=request,
        )
        assert 'href="/gamedays/gamedays/2030/A/"' in html
        assert "switch-league" not in html

    def test_card_default_open_link_renders_in_both_languages(self):
        card = dict(
            INFO_CARD,
            rows=[
                {
                    "status_text": None,
                    "event": None,
                    "text": "Row",
                    "label": "",
                    "previous_score": "",
                    "url": "/open/",
                    "status": None,
                }
            ],
        )

        with translation.override("de"):
            german = render_to_string("home/partials/card.html", {"card": card})
        with translation.override("en"):
            english = render_to_string("home/partials/card.html", {"card": card})

        assert ">Öffnen</a>" in german
        assert ">Open</a>" in english
        assert "home.cards.open_link" not in german + english

    def test_card_fallback_link_renders_in_both_languages(self):
        card = dict(INFO_CARD, fallback={"url": "/more/", "label": "Zurück"})

        with translation.override("de"):
            german = render_to_string("home/partials/card.html", {"card": card})
        with translation.override("en"):
            english = render_to_string("home/partials/card.html", {"card": card})

        assert "&hellip;oder Zurück</a>" in german
        assert "&hellip;or Zurück</a>" in english
        assert "home.cards.fallback" not in german + english

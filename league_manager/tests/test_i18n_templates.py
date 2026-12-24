"""German and English rendering of the shared templates (i18n extraction).

German is the default language (``LANGUAGE_CODE``), so the HTTP assertions are
German unless a request asks for English; the English rendering tests either send
the language cookie or render the template under ``translation.override("en")``.
"""

import pytest
from django.template.loader import render_to_string
from django.test import RequestFactory
from django.utils import translation


@pytest.mark.django_db
# query-assertion-exempt: template rendering through the request stack; the 404 handler's query use is Django's own
def test_not_found_page_renders_the_base_layout_in_german(client):
    response = client.get("/this-path-does-not-exist/")

    page = response.content.decode()
    assert response.status_code == 404
    assert '<html lang="de">' in page
    assert "404 - Spielzug incomplete" in page
    # base layout: header and footer through their catalogs
    assert "Hilfe" in page
    assert "Anmelden" in page
    assert "Impressum" in page
    assert "Datenschutz" in page


def test_not_found_page_renders_english_from_the_catalog():
    request = RequestFactory().get("/this-path-does-not-exist/")

    with translation.override("en"):
        page = render_to_string("404.html", request=request)

    assert '<html lang="en">' in page
    assert "404 - Incomplete play" in page
    assert "Help" in page
    assert "Sign in" in page
    assert "Legal notice" in page
    assert "Privacy policy" in page
    assert "404 - Spielzug incomplete" not in page


def test_403_and_500_pages_render_in_both_languages():
    request = RequestFactory().get("/")

    with translation.override("de"):
        forbidden = render_to_string("403.html", request=request)
        server_error = render_to_string("500.html", request=request)
    with translation.override("en"):
        forbidden_en = render_to_string("403.html", request=request)
        server_error_en = render_to_string("500.html", request=request)

    assert "403 - Kein Zugriff" in forbidden
    assert "403 - Access denied" in forbidden_en
    assert "500 - Disqualifikation" in server_error
    assert "500 - Disqualification" in server_error_en


def test_database_error_template_renders_in_both_languages():
    with translation.override("de"):
        german = render_to_string("league_manager/db_error.html")
    with translation.override("en"):
        english = render_to_string("league_manager/db_error.html")

    assert 'lang="de"' in german
    assert "Datenbank nicht erreichbar" in german
    assert 'lang="en"' in english
    assert "Database unreachable" in english
    assert "Datenbank nicht erreichbar" not in english


def test_help_index_renders_in_both_languages():
    request = RequestFactory().get("/help/")
    context = {
        "title": "Hilfe",
        "featured_topics": [
            {
                "title": "Erste Schritte",
                "summary": "Kurz erklärt",
                "icon": "bi-play",
                "slug": "getting-started",
            }
        ],
        "help_groups": [],
    }

    with translation.override("de"):
        german = render_to_string("help/index.html", context, request=request)
    with translation.override("en"):
        english = render_to_string("help/index.html", context, request=request)

    assert "Kurze, themenbezogene Anleitungen. Videos und Tutorials ergänzen" in german
    assert "Ansehen" in german
    assert "Short, topic-based guides. We add videos and tutorials" in english
    assert "View" in english
    assert "league_manager.help.intro" not in german
    assert "league_manager.help.intro" not in english


def test_demo_info_renders_in_both_languages():
    request = RequestFactory().get("/demo/")
    context = {"demo_credentials": []}

    with translation.override("de"):
        german = render_to_string("demo/demo_info.html", context, request=request)
    with translation.override("en"):
        english = render_to_string("demo/demo_info.html", context, request=request)

    for page in (german, english):
        # base.html renders its own <title>; the child's title block is inert.
        assert "<title>LeagueSphere</title>" in page
        assert "league_manager.demo." not in page
    assert "Demo-Umgebung" in german and "Demo-Konten" in german
    assert "Game Demo Environment" in english and "Demo Accounts" in english


def test_maintenance_page_renders_in_both_languages():
    request = RequestFactory().get("/")

    with translation.override("de"):
        german = render_to_string("league_manager/maintenance.html", request=request)
    with translation.override("en"):
        english = render_to_string("league_manager/maintenance.html", request=request)

    assert "Auszeit - Wartung der Seite" in german
    assert "Vielen Dank für dein Verständnis." in german
    assert "Time-out - Site maintenance" in english
    assert "Thank you for your understanding." in english
    assert "Auszeit - Wartung der Seite" not in english

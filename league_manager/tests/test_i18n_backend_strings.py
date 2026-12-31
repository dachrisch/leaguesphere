"""English rendering of league_manager backend strings (i18n extraction)."""

import pytest
from django.core.cache import cache
from django.test import SimpleTestCase
from django.urls import reverse
from django.utils import translation

from league_manager.views import database_error_view


def test_database_error_view_is_translatable(rf):
    request = rf.get("/database-error/")

    with translation.override("de"):
        german = database_error_view(request)
    with translation.override("en"):
        english = database_error_view(request)

    assert german.status_code == english.status_code == 503
    assert '<html lang="de">' in german.content.decode()
    assert '<html lang="en">' in english.content.decode()
    assert "Datenbank nicht erreichbar" in german.content.decode()
    assert "Database unreachable" in english.content.decode()
    assert "Datenbank nicht erreichbar" not in english.content.decode()


@pytest.mark.django_db
# query-assertion-exempt: the guard reads a cached probe; query budgets are asserted in test_db_guard.py
def test_db_guard_error_page_uses_the_active_language(client):
    cache.set("db_connection_status", False, 5)
    try:
        with translation.override("en"):
            response = client.get(reverse("database-error"))
    finally:
        cache.delete("db_connection_status")

    assert response.status_code == 503
    assert b'<html lang="en">' in response.content
    assert b"Database unreachable" in response.content
    assert b"Datenbank nicht erreichbar" not in response.content


class ChatAgentTranslationTests(SimpleTestCase):
    def test_agent_questions_and_labels_are_translated(self):
        from league_manager.chat_agent.paths import BUG_PATH

        with translation.override("de"):
            assert (
                str(BUG_PATH.questions["steps"])
                == "Was hast du gemacht, bevor das Problem aufgetreten ist?"
            )
            assert str(BUG_PATH.label) == "Fehler"
        with translation.override("en"):
            assert (
                str(BUG_PATH.questions["steps"])
                == "What did you do before the problem occurred?"
            )
            assert str(BUG_PATH.label) == "Bug"

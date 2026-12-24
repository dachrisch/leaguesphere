"""The dbaccess backend renders German by default and English from its catalog.

The de catalog carries the wording the UI shows today, so the German
assertions below are the visible text; the English ones prove the en catalog
is filled for the same keys.
"""

from unittest.mock import patch

from django import forms
from django.db import connection
from django.test import SimpleTestCase
from django.urls import reverse
from django.utils import translation

import pytest

from dbaccess.forms import AccessRequestForm
from dbaccess.models import AccessRequest, GrantableTable
from gamedays.tests.setup_factories.factories import UserFactory


class DbaccessFormI18nTest(SimpleTestCase):
    def setUp(self):
        super().setUp()
        patcher = patch.object(
            connection.introspection,
            "table_names",
            return_value=[],
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_form_labels_and_help_texts_render_in_both_languages(self):
        form = AccessRequestForm()

        with translation.override("de"):
            assert str(form["ttl_hours"].label) == "How long (hours)"
            assert "Sicherungskopie" in str(form["may_delete"].help_text)
            assert str(form["purpose"].label) == "What needs fixing"

        with translation.override("en"):
            assert str(form["ttl_hours"].label) == "How long (hours)"
            assert "backup copy" in str(form["may_delete"].help_text)
            assert str(form["purpose"].label) == "What needs fixing"

    def test_ttl_help_formats_the_cap_at_runtime(self):
        form = AccessRequestForm()

        with translation.override("de"):
            assert "1 to 8 hours" in str(form["ttl_hours"].help_text)

        with translation.override("en"):
            assert "1 to 8 hours" in str(form["ttl_hours"].help_text)

    def test_table_validation_error_renders_in_both_languages(self):
        def error():
            form = AccessRequestForm()
            form.cleaned_data = {"tables": []}
            try:
                form.clean_tables()
            except forms.ValidationError as exc:
                return exc.messages[0]
            raise AssertionError("clean_tables accepted an empty selection")

        with translation.override("de"):
            assert error() == "Pick at least one table."

        with translation.override("en"):
            assert error() == "Pick at least one table."


class DbaccessModelI18nTest(SimpleTestCase):
    def test_model_help_texts_render_in_both_languages(self):
        field = AccessRequest._meta.get_field("may_insert")

        with translation.override("de"):
            assert str(field.help_text) == (
                "Darf neue Zeilen in den gewählten Tabellen anlegen"
            )

        with translation.override("en"):
            assert str(field.help_text) == (
                "May create new rows in the selected tables"
            )


@pytest.mark.django_db
def test_a_login_without_letters_or_digits_gets_a_form_error(
    client, django_assert_num_queries
):
    user = UserFactory(username="___", is_staff=True)
    GrantableTable.objects.all().delete()
    table = GrantableTable.objects.create(name="gamedays_team", grantable=True)
    client.force_login(user)

    with django_assert_num_queries(11):
        response = client.post(
            reverse("dbaccess-create"),
            {
                "purpose": "fix the standings",
                "ticket_url": "",
                "ttl_hours": 2,
                "tables": [table.pk],
            },
        )

    assert response.status_code == 200
    assert "no database account can be named after you" in response.content.decode()

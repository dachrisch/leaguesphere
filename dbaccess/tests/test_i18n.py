"""The dbaccess backend renders German by default and English from its catalog.

The de catalog carries the wording the UI shows today, so the German
assertions below are the visible text; the English ones prove the en catalog
is filled for the same keys.
"""

from django import forms
from django.test import SimpleTestCase
from django.utils import translation

from dbaccess.forms import AccessRequestForm
from dbaccess.models import AccessRequest


class DbaccessFormI18nTest(SimpleTestCase):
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

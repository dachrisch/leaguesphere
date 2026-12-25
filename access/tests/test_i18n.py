"""The access backend renders German by default and English from its catalog.

The de catalog carries the wording the UI shows today, so the German
assertions below are the visible text; the English ones prove the en catalog
is filled for the same keys.
"""

from types import SimpleNamespace

import pytest

from django.test import SimpleTestCase
from django.utils import translation
from django.utils.translation import ngettext

from access.admin import _set_mode
from access.league_admin import TeamAdminForm
from access.service import invitations, roles
from access.templatetags.access_display import refusal_sentence
from access.views.audit import _actor
from access.views.invite import SignupForm


class AccessCatalogRenderTest(SimpleTestCase):
    def test_signup_form_labels_render_in_both_languages(self):
        form = SignupForm()

        with translation.override("de"):
            assert str(form["first_name"].label) == "Vorname"
            assert str(form["last_name"].label) == "Nachname"

        with translation.override("en"):
            assert str(form["first_name"].label) == "First name"
            assert str(form["last_name"].label) == "Last name"

    def test_role_error_message_renders_in_both_languages(self):
        def message():
            with pytest.raises(roles.RoleError) as error:
                roles.find_user("")
            return str(error.value)

        with translation.override("de"):
            assert message() == "Bitte Benutzername oder E-Mail-Adresse angeben."

        with translation.override("en"):
            assert message() == "Please enter a username or email address."

    def test_invitation_constants_render_in_both_languages(self):
        with translation.override("de"):
            assert str(invitations.EXPIRED) == (
                "Diese Einladung ist abgelaufen oder schon benutzt."
            )
        with translation.override("en"):
            assert str(invitations.EXPIRED) == (
                "This invitation has expired or was already used."
            )

    def test_refusal_sentence_renders_in_both_languages(self):
        refusal = {"action": "unknown.key", "scope": ""}

        with translation.override("de"):
            assert refusal_sentence(refusal) == "Dir fehlt das Recht „diese Aktion“."

        with translation.override("en"):
            assert refusal_sentence(refusal) == ('You lack the right "this action".')

    def test_deleted_actor_label_renders_in_both_languages(self):
        row = SimpleNamespace(actor=None, actor_label="user:9")

        with translation.override("de"):
            assert _actor(row) == "gelöschter Benutzer #9"

        with translation.override("en"):
            assert _actor(row) == "deleted user #9"

    def test_plural_message_uses_one_and_other(self):
        one = "access.admin.copied_one"
        other = "access.admin.copied_other"

        with translation.override("de"):
            assert ngettext(one, other, 1) % {"count": 1, "league": "L"} == (
                "1 Vorgabe für L kopiert."
            )
            assert ngettext(one, other, 2) % {"count": 2, "league": "L"} == (
                "2 Vorgaben für L kopiert."
            )

        with translation.override("en"):
            assert ngettext(one, other, 1) % {"count": 1, "league": "L"} == (
                "1 template copied to L."
            )
            assert ngettext(one, other, 2) % {"count": 2, "league": "L"} == (
                "2 templates copied to L."
            )

    def test_team_admin_form_league_label_renders_in_both_languages(self):
        field = TeamAdminForm().fields["league"]

        with translation.override("de"):
            assert str(field.label) == "Liga"
            assert str(field.help_text) == (
                "Das Team wird der aktuellen Saison dieser Liga zugeordnet."
            )

        with translation.override("en"):
            assert str(field.label) == "League"
            assert str(field.help_text) == (
                "The team is assigned to this league's current season."
            )

    def test_rollout_action_description_is_lazy(self):
        action = _set_mode("on")

        with translation.override("de"):
            assert str(action.short_description) == "Ausgewählte Zeilen auf on setzen"

        with translation.override("en"):
            assert str(action.short_description) == "Set selected rows to on"

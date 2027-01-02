"""Flag & Fun registration admin: ``association``, ``team`` and ``withdrawn_at`` are read-only.

Regression coverage for leaguesphere#3542 post-merge audit: staff must not be able
to re-home a registration to another association or team (or back-date a withdrawal)
through the Django admin, bypassing the ``flagfun.manage`` check and the service-layer
rule that association and team are immutable after creation.
"""

from django.contrib import admin
from django.contrib.auth.models import User
from django.test import Client, RequestFactory, TestCase

from gamedays.admin import FlagFunRegistrationAdmin
from gamedays.models import (
    Association,
    FlagFunRegistration,
    Team,
)


class FlagFunRegistrationAdminReadOnlyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.association = Association.objects.create(abbr="FF", name="Flag & Fun")
        cls.other_association = Association.objects.create(
            abbr="FF2", name="Flag & Fun Two"
        )
        cls.team = Team.objects.create(
            name="Team A",
            description="Team A",
            location="x",
            association=cls.association,
        )
        cls.user = User.objects.create_superuser(
            username="flagfun-admin", email="admin@example.com", password="pw"
        )
        cls.registration = FlagFunRegistration.objects.create(
            team=cls.team,
            association=cls.association,
            tournament_name="Spring Cup",
            date_from="2026-05-01",
            contact_name="Admin",
            created_by=cls.user,
        )

    # query-assertion-exempt: inspects ModelAdmin.readonly_fields attribute only, no DB query
    def test_readonly_fields_include_association_and_withdrawn_at(self):
        model_admin = admin.site._registry[FlagFunRegistration]
        self.assertIsInstance(model_admin, FlagFunRegistrationAdmin)
        self.assertIn("association", model_admin.readonly_fields)
        self.assertIn("team", model_admin.readonly_fields)
        self.assertIn("withdrawn_at", model_admin.readonly_fields)
        # the previously read-only fields are still read-only
        self.assertIn("created_by", model_admin.readonly_fields)
        self.assertIn("created_at", model_admin.readonly_fields)
        self.assertIn("updated_at", model_admin.readonly_fields)
        self.assertIn("withdrawn_by", model_admin.readonly_fields)

    # query-assertion-exempt: inspects ModelAdmin.get_readonly_fields return value only, no DB query
    def test_get_readonly_fields_includes_association_and_withdrawn_at(self):
        model_admin = admin.site._registry[FlagFunRegistration]
        request = RequestFactory().get("/admin/gamedays/flagfunregistration/")
        request.user = self.user
        fields = model_admin.get_readonly_fields(request, self.registration)
        self.assertIn("association", fields)
        self.assertIn("team", fields)
        self.assertIn("withdrawn_at", fields)

    # query-assertion-exempt: inspects ModelAdmin.has_add_permission only, no DB query
    def test_has_add_permission_is_false(self):
        model_admin = admin.site._registry[FlagFunRegistration]
        self.assertFalse(model_admin.has_add_permission(None))

    def test_change_form_renders_association_team_and_withdrawn_at_read_only(self):
        client = Client()
        client.login(username="flagfun-admin", password="pw")
        from django.urls import reverse

        url = reverse(
            "admin:gamedays_flagfunregistration_change",
            args=[self.registration.pk],
        )
        with self.assertNumQueries(11):
            response = client.get(url)
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        # all three fields are present on the form but rendered as read-only divs,
        # never as editable inputs, so staff cannot re-home association or team in admin
        self.assertIn('class="form-row field-association"', html)
        self.assertIn('class="form-row field-team"', html)
        self.assertIn('class="form-row field-withdrawn_at"', html)
        self.assertIn('<div class="readonly">', html)
        self.assertNotIn('name="association"', html)
        self.assertNotIn('name="team"', html)
        self.assertNotIn('name="withdrawn_at"', html)

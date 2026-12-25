"""The admin form of a game asks for its officials (#3391)."""

from django.contrib import admin
from django.contrib.auth.models import User
from django.test import RequestFactory, TestCase

from gamedays.models import Gameinfo


class GameinfoAdminFormTest(TestCase):
    def test_officials_are_required(self):
        request = RequestFactory().get("/")
        request.user = User(is_superuser=True, is_staff=True, is_active=True)
        model_admin = admin.site._registry[Gameinfo]
        with self.assertNumQueries(0):
            fields = model_admin.get_form(request).base_fields
        assert fields["officials"].required is True
        # any other foreign key keeps the model's own rule
        model_field = Gameinfo._meta.get_field("league_group")
        assert fields["league_group"].required is not model_field.blank

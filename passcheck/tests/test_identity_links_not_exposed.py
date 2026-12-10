"""R2-2: the new ``Person.user`` / ``Official.user`` links never reach an API payload."""

from datetime import datetime

from django.contrib.auth.models import User
from django.test import TestCase

from gamedays.models import Person
from officials.api.serializers import OfficialSerializer
from officials.models import Official
from passcheck.service.passcheck_service import PasscheckService
from passcheck.tests.setup_factories.db_setup_passcheck import DbSetupPasscheck


class IdentityLinksNotExposedTest(TestCase):
    def test_the_roster_payload_has_no_user_key(self):
        team, *_ = DbSetupPasscheck.create_playerlist_for_team()
        Person.objects.update(user=None)
        person = Person.objects.order_by("pk").first()
        person.user = User.objects.create_user("linked.player")
        person.save(update_fields=["user"])

        with self.assertNumQueries(5):
            roster = PasscheckService().get_roster(team.pk, datetime.today().year)[
                "team"
            ]["roster"]

        assert roster
        assert all("user" not in player for player in roster)

    def test_the_officials_payload_has_no_user_key(self):
        official = Official.objects.create(
            first_name="Rita",
            last_name="Ref",
            team=DbSetupPasscheck.create_playerlist_for_team()[0],
            user=User.objects.create_user("linked.official"),
        )

        with self.assertNumQueries(1):
            data = OfficialSerializer(instance=official).data

        assert "user" not in data
        assert "external_id" not in data

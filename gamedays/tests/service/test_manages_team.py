from unittest.mock import MagicMock

from django.test import SimpleTestCase

from gamedays.models import Team
from gamedays.service.team_permission import PermissionHelper


class ManagesTeamTests(SimpleTestCase):
    def test_manages_team_is_staff_or_the_team_account(self):
        team = Team(name="team-account")

        assert PermissionHelper.manages_team(
            MagicMock(is_staff=False, username="team-account"), team
        )
        assert PermissionHelper.manages_team(
            MagicMock(is_staff=True, username="someone"), team
        )
        assert not PermissionHelper.manages_team(
            MagicMock(is_staff=False, username="someone"), team
        )

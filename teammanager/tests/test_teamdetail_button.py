from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from gamedays.models import (
    Association,
    Permissions,
    Team,
    UserPermissions,
    UserProfile,
)


class TeamdetailAllowButtonViewTest(TestCase):
    """`teamdetail` must call `check_teammanager()` (R0-2), not test the bound method."""

    def setUp(self):
        association = Association.objects.create(abbr="ASSOC", name="Association")
        self.team = Team.objects.create(
            name="Team",
            description="Team Description",
            location="Nuremberg",
            association=association,
        )
        self.url = reverse("teamdetail", kwargs={"team_id": self.team.pk})

    def _user(self, username, team, teammanager):
        user = User.objects.create_user(username=username, password="pw")
        profile = UserProfile.objects.create(user=user, team=team)
        if teammanager:
            permission, _ = Permissions.objects.get_or_create(name="Teammanager")
            UserPermissions.objects.create(permission=permission, user=profile)
        return user

    def _allow_button_view(self, user=None):
        if user is not None:
            self.client.force_login(user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        return response.context["allow_button_view"]

    def test_team_member_without_teammanager_row_is_denied(self):
        user = self._user("member", self.team, teammanager=False)
        self.assertFalse(self._allow_button_view(user))

    def test_team_manager_is_allowed(self):
        user = self._user("manager", self.team, teammanager=True)
        self.assertTrue(self._allow_button_view(user))

    def test_manager_of_other_team_is_denied(self):
        other = Team.objects.create(
            name="Other",
            description="d",
            location="Munich",
            association=self.team.association,
        )
        user = self._user("other_manager", other, teammanager=True)
        self.assertFalse(self._allow_button_view(user))

    def test_superuser_is_allowed(self):
        user = User.objects.create_superuser("root", password="pw")
        self.assertTrue(self._allow_button_view(user))

    def test_anonymous_is_denied(self):
        self.assertFalse(self._allow_button_view())

    def test_query_count_for_member_check(self):
        user = self._user("member", self.team, teammanager=False)
        self.client.force_login(user)
        with self.assertNumQueries(9):
            self.client.get(self.url)

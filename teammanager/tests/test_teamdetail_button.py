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
        # The counts below are for a warm process: the first page rendered in a
        # process also loads the site configuration and the league menu, which
        # made them depend on which test ran first in the shard.
        self.client.get(self.url)

    def _user(self, username, team, teammanager):
        user = User.objects.create_user(username=username, password="pw")
        profile = UserProfile.objects.create(user=user, team=team)
        if teammanager:
            permission, _ = Permissions.objects.get_or_create(name="Teammanager")
            UserPermissions.objects.create(permission=permission, user=profile)
        return user

    def test_team_member_without_teammanager_row_is_denied(self):
        user = self._user("member", self.team, teammanager=False)
        self.client.force_login(user)
        self.client.get(self.url)  # warm this user's own caches, not counted
        with self.assertNumQueries(12):
            response = self.client.get(self.url)
        self.assertFalse(response.context["allow_button_view"])

    def test_team_manager_is_allowed(self):
        user = self._user("manager", self.team, teammanager=True)
        self.client.force_login(user)
        self.client.get(self.url)  # warm this user's own caches, not counted
        with self.assertNumQueries(14):
            response = self.client.get(self.url)
        self.assertTrue(response.context["allow_button_view"])

    def test_manager_of_other_team_is_denied(self):
        other = Team.objects.create(
            name="Other",
            description="d",
            location="Munich",
            association=self.team.association,
        )
        user = self._user("other_manager", other, teammanager=True)
        self.client.force_login(user)
        self.client.get(self.url)  # warm this user's own caches, not counted
        with self.assertNumQueries(10):
            response = self.client.get(self.url)
        self.assertFalse(response.context["allow_button_view"])

    def test_superuser_is_allowed(self):
        user = User.objects.create_superuser("root", password="pw")
        self.client.force_login(user)
        self.client.get(self.url)  # warm this user's own caches, not counted
        with self.assertNumQueries(7):
            response = self.client.get(self.url)
        self.assertTrue(response.context["allow_button_view"])

    def test_anonymous_is_denied(self):
        with self.assertNumQueries(5):
            response = self.client.get(self.url)
        self.assertFalse(response.context["allow_button_view"])

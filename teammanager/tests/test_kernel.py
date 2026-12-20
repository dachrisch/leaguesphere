"""R3-5: the team manager views decide ``roster.edit`` through the kernel.

*Off* keeps today's answers and refusals (a redirect to the login, or back to
the team for a refused delete); *on* asks the kernel: a team manager grant of
the team, its league's admin. ``deleteuser`` is POST-only (the declared
equivalence diff); ``edituser`` renders on GET and writes on POST.
"""

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import OFF, ON
from gamedays.models import Permissions, UserPermissions, UserProfile
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches


class _Case(TestCase):
    mode = ON

    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        w = cls.w
        cls.tm_x = w.user_with("tm-x", preset="TEAM_MANAGER", team=w.x).user
        cls.la_b = w.user_with("la-b", preset="LEAGUE_ADMIN", league=w.b).user
        cls.player = UserProfile.objects.create(team=w.x, firstname="P")
        # today's team manager: a profile with the Teammanager permission row
        cls.legacy_tm = User.objects.create_user("legacy-tm")
        profile = UserProfile.objects.create(user=cls.legacy_tm, team=w.x)
        permission = Permissions.objects.create(name="Teammanager")
        UserPermissions.objects.create(permission=permission, user=profile)

    def setUp(self):
        set_rollout(league="all", area="all", mode=self.mode)

    def send(self, user, name, kwargs, queries, method="get", data=None):
        if user is not None:
            self.client.force_login(user)
        pin_request_path_caches()
        url = reverse(name, kwargs=kwargs)
        with self.assertNumQueries(queries):
            return getattr(self.client, method)(url, data or {})


class TestOn(_Case):
    def test_team_manager_grant_edits_its_players(self):
        response = self.send(self.tm_x, "edituser", {"user_id": self.player.pk}, 8)
        assert response.status_code == 200

    def test_another_leagues_admin_is_refused_with_403(self):
        response = self.send(self.la_b, "edituser", {"user_id": self.player.pk}, 7)
        assert response.status_code == 403

    def test_the_legacy_team_manager_without_a_grant_is_refused(self):
        response = self.send(self.legacy_tm, "createuser", {"team_id": self.w.x.pk}, 7)
        assert response.status_code == 403

    # query-assertion-exempt: the request's count is asserted in send()
    def test_team_manager_grant_deletes_a_player_by_post(self):
        response = self.send(
            self.tm_x, "deleteuser", {"user_id": self.player.pk}, 10, "post"
        )
        assert response.status_code == 302
        assert not UserProfile.objects.filter(pk=self.player.pk).exists()

    def test_anonymous_is_sent_to_the_login(self):
        response = self.send(None, "editteam", {"team_id": self.w.x.pk}, 3)
        assert response.status_code == 302
        assert "next=" in response["Location"]


class TestOff(_Case):
    mode = OFF

    # query-assertion-exempt: the request's count is asserted in send()
    def test_a_refused_edit_redirects_to_the_login_as_today(self):
        other = UserProfile.objects.create(team=self.w.y, firstname="Q")
        response = self.send(self.legacy_tm, "edituser", {"user_id": other.pk}, 9)
        assert response.status_code == 302
        assert response["Location"] == reverse("login")

    def test_todays_team_manager_edits(self):
        # 12 = 11 + the Club select choices the team form renders (#3240)
        response = self.send(self.legacy_tm, "editteam", {"team_id": self.w.x.pk}, 12)
        assert response.status_code == 200

    # query-assertion-exempt: the request's count is asserted in send()
    def test_a_refused_delete_returns_to_the_team_and_keeps_the_player(self):
        other = UserProfile.objects.create(team=self.w.y, firstname="Q")
        response = self.send(
            self.legacy_tm, "deleteuser", {"user_id": other.pk}, 10, "post"
        )
        assert response.status_code == 302
        assert response["Location"] == reverse(
            "teamdetail", kwargs={"team_id": self.w.y.pk}
        )
        assert UserProfile.objects.filter(pk=other.pk).exists()

    # query-assertion-exempt: the request's count is asserted in send()
    def test_delete_is_post_only(self):
        response = self.send(
            self.legacy_tm, "deleteuser", {"user_id": self.player.pk}, 0
        )
        assert response.status_code == 405
        assert UserProfile.objects.filter(pk=self.player.pk).exists()

    def test_anonymous_goes_to_the_login_as_today(self):
        response = self.send(None, "createuser", {"team_id": self.w.x.pk}, 1)
        assert response["Location"] == reverse("login")


class TestOffForms(_Case):
    """Today's form handling behind the decision (area *off*)."""

    mode = OFF

    # query-assertion-exempt: the call's count is asserted in send()
    def test_superuser_opens_the_create_form(self):
        admin = User.objects.create_superuser("admin")
        response = self.send(admin, "createuser", {"team_id": self.w.x.pk}, 4)
        assert response.status_code == 200

    # query-assertion-exempt: the call's count is asserted in send()
    def test_create_with_a_valid_form_adds_the_player(self):
        response = self.send(
            self.legacy_tm,
            "createuser",
            {"team_id": self.w.x.pk},
            9,
            "post",
            {"firstname": "New", "lastname": "L", "playernumber": 7},
        )
        assert response.status_code == 302
        assert UserProfile.objects.filter(firstname="New", team=self.w.x).exists()

    def test_create_with_an_invalid_form_shows_an_empty_form(self):
        response = self.send(
            self.legacy_tm,
            "createuser",
            {"team_id": self.w.x.pk},
            8,
            "post",
            {"playernumber": "x"},
        )
        assert response.status_code == 200

    def test_edit_team_with_an_invalid_form_shows_the_team(self):
        # 12 = 11 + the Club select choices the team form renders (#3240)
        response = self.send(
            self.legacy_tm, "editteam", {"team_id": self.w.x.pk}, 12, "post", {}
        )
        assert response.status_code == 200

    def test_edit_player_saves_a_valid_form(self):
        response = self.send(
            self.legacy_tm,
            "edituser",
            {"user_id": self.player.pk},
            11,
            "post",
            {"firstname": "Renamed", "lastname": "L", "playernumber": 7},
        )
        assert response.status_code == 302
        self.player.refresh_from_db()
        assert self.player.firstname == "Renamed"

    def test_edit_player_with_an_invalid_form_shows_the_player(self):
        response = self.send(
            self.legacy_tm,
            "edituser",
            {"user_id": self.player.pk},
            11,
            "post",
            {"playernumber": "x"},
        )
        assert response.status_code == 200

    def test_anonymous_goes_to_the_login_everywhere(self):
        for name, kwargs, method in (
            ("editteam", {"team_id": self.w.x.pk}, "get"),
            ("edituser", {"user_id": self.player.pk}, "get"),
            ("deleteuser", {"user_id": self.player.pk}, "post"),
        ):
            response = self.send(None, name, kwargs, 1, method)
            assert response["Location"] == reverse("login")

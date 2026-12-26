"""The Orga menu entry for league managers creating a new team."""

from django.contrib.auth.models import User
from django.test import RequestFactory, TestCase, override_settings

from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import Actor, authz_scope
from core.authz.sources import REQUEST_ATTR
from teammanager.menu import TeammanagerMenuOrgaEntry


@override_settings(AUTHZ_CONTEXT=True)
class TeamCreateMenuTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        cls.la = cls.w.user_with(
            "team-menu-la", preset="LEAGUE_ADMIN", league=cls.w.a
        ).user
        cls.regular = User.objects.create_user("team-menu-regular")
        cls.staff = User.objects.create_user("team-menu-staff", is_staff=True)

    def items(self, user, league):
        request = RequestFactory().get("/")
        request.user = user
        with authz_scope(Actor(user=user), league.pk):
            setattr(request, REQUEST_ATTR, object())
            return TeammanagerMenuOrgaEntry().get_menu_items(request)

    # query-assertion-exempt: menu visibility matrix
    def test_league_admin_sees_the_entry_in_their_active_league(self):
        set_rollout(league=self.w.a, area="gamedays", mode="on")
        set_rollout(league=self.w.b, area="gamedays", mode="on")
        launch = self.items(self.la, self.w.a)
        assert launch
        assert [item["name"] for item in launch] == [
            "Team anlegen",
            "offene Teamwechsel",
        ]
        assert launch[0]["url"] == "/teammanager/team/new/"
        assert launch[1]["url"] == "/teammanager/team-leave/"
        assert self.items(self.la, self.w.b) == []
        assert self.items(self.regular, self.w.a) == []

    # query-assertion-exempt: menu visibility matrix
    def test_staff_keeps_the_entry_while_the_area_is_off_only(self):
        assert len(self.items(self.staff, self.w.a)) == 2
        set_rollout(league=self.w.a, area="gamedays", mode="on")
        assert self.items(self.staff, self.w.a) == []

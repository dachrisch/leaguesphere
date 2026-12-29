"""R5-2: the team manager reads by grant under the ``visibility`` area.

World (``access.tests.world``): league A holds X and Y, league B holds Z.
*On* a team outside the actor's rosters is a 404 (R49) and the team list is
the actor's visible set; *off* is today (the page renders, the list is full);
*shadow* keeps today and records the comparison.
"""

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import Actor
from core.authz.sources import SESSION_KEY
from gamedays.models import Achievement, PlayerAchievement, UserProfile
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches


class _Case(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        w = cls.w
        cls.tm_x = w.user_with("tm-x", preset="TEAM_MANAGER", team=w.x).user
        cls.tm_y = w.user_with("tm-y", preset="TEAM_MANAGER", team=w.y).user
        cls.la_a = w.user_with("la-a", preset="LEAGUE_ADMIN", league=w.a).user
        cls.la_b = w.user_with("la-b", preset="LEAGUE_ADMIN", league=w.b).user
        cls.sa = w.user_with("sa", preset="SYSTEM_ADMIN").user
        cls.nobody = User.objects.create_user("nobody")
        # a user with a profile but no manager right: today's page renders for it
        outsider = User.objects.create_user("outsider")
        UserProfile.objects.create(user=outsider, team=w.z, firstname="Out")
        cls.outsider = outsider
        cls.player_x = UserProfile.objects.create(
            team=w.x, firstname="Pia", lastname="X"
        )

    def setUp(self):
        pin_request_path_caches()

    def team(self, user, team, queries=None):
        if user is not None:
            self.client.force_login(user)
        pin_request_path_caches()
        url = reverse("teamdetail", kwargs={"team_id": team.pk})
        if queries is not None:
            with self.assertNumQueries(queries):
                return self.client.get(url)
        return self.client.get(url)

    def player(self, user, player, queries=None):
        if user is not None:
            self.client.force_login(user)
        pin_request_path_caches()
        url = reverse("playerdetail", kwargs={"player_id": player.pk})
        if queries is not None:
            with self.assertNumQueries(queries):
                return self.client.get(url)
        return self.client.get(url)


class TestTeamDetailOn(_Case):
    def setUp(self):
        super().setUp()
        # the two areas switch together (D33): rosters on keeps the legacy
        # thunk out of the page's ``roster.edit`` decision
        set_rollout(league="all", area="all", mode="on")

    # query-assertion-exempt: full requests through the middleware; the team-detail count is a page budget, not a visibility budget
    def test_a_team_manager_sees_its_own_team_and_not_another(self):
        assert self.team(self.tm_x, self.w.x).status_code == 200
        assert self.team(self.tm_x, self.w.z).status_code == 404

    # query-assertion-exempt: full requests through the middleware; the team-detail count is a page budget, not a visibility budget
    def test_a_league_admin_sees_its_league_only(self):
        assert self.team(self.la_a, self.w.x).status_code == 200
        assert self.team(self.la_a, self.w.y).status_code == 200
        assert self.team(self.la_a, self.w.z).status_code == 404

    # query-assertion-exempt: full requests through the middleware; the team-detail count is a page budget, not a visibility budget
    def test_a_stranger_and_an_anonymous_actor_get_a_404(self):
        assert self.team(self.nobody, self.w.x).status_code == 404
        assert self.team(None, self.w.x).status_code == 404

    # query-assertion-exempt: full requests through the middleware; the team-detail count is a page budget, not a visibility budget
    def test_a_player_follows_its_team(self):
        assert self.player(self.tm_x, self.player_x).status_code == 200
        assert self.player(self.la_b, self.player_x).status_code == 404

    # query-assertion-exempt: full requests through the middleware; the team-detail count is a page budget, not a visibility budget
    def test_a_player_without_a_team_is_not_gated(self):
        teamless = UserProfile.objects.create(
            team=None, firstname="No", lastname="Team"
        )
        assert self.player(None, teamless).status_code == 200

    # query-assertion-exempt: full requests through the middleware; the team-detail count is a page budget, not a visibility budget
    def test_a_players_achievements_render(self):
        goal = Achievement.objects.create(name="Goal")
        assist = Achievement.objects.create(name="Assist")
        for achievement, value in ((goal, 2), (assist, 1)):
            PlayerAchievement.objects.create(
                player=self.player_x,
                achievement=achievement,
                value=value,
                game=self.w.g1,
            )
        response = self.player(self.tm_x, self.player_x)
        assert response.status_code == 200
        assert response.context["achievements"] != {}


class TestTeamDetailOff(_Case):
    def setUp(self):
        super().setUp()
        set_rollout(league="all", area="visibility", mode="off")

    # query-assertion-exempt: full requests through the middleware; the team-detail count is a page budget, not a visibility budget
    def test_today_every_team_renders(self):
        assert self.team(self.outsider, self.w.x).status_code == 200
        assert self.team(None, self.w.x).status_code == 200


class TestTeamDetailShadow(_Case):
    def setUp(self):
        super().setUp()
        set_rollout(league="all", area="visibility", mode="shadow")

    # query-assertion-exempt: a shadow decision's count is not a response budget
    def test_today_renders_and_the_narrowing_is_logged(self):
        with self.assertLogs("authz.shadow", "WARNING") as logs:
            response = self.team(self.outsider, self.w.x)
        assert response.status_code == 200
        assert "area=visibility" in logs.output[0]
        assert "kind=narrowing" in logs.output[0]


@override_settings(AUTHZ_CONTEXT=True)
class TestTeamList(_Case):
    def setUp(self):
        super().setUp()
        self.client = Client()

    def list_teams(self, user, league):
        # log in first: force_login flushes a session of another user, which
        # would drop the active league set before it
        if user is not None:
            self.client.force_login(user)
        else:
            self.client.logout()
        session = self.client.session
        session[SESSION_KEY] = league.pk
        session.save()
        pin_request_path_caches()
        return self.client.get(reverse("teammanager"))

    def names(self, response):
        return {team.name for team in response.context["teams"]}

    # query-assertion-exempt: full requests through the middleware; the team-detail count is a page budget, not a visibility budget
    def test_with_the_area_on_the_list_is_the_visible_set(self):
        set_rollout(league="all", area="visibility", mode="on")
        assert self.names(self.list_teams(self.la_a, self.w.a)) == {"X", "Y"}
        assert self.names(self.list_teams(self.la_b, self.w.b)) == {"Z"}
        assert self.names(self.list_teams(self.tm_x, self.w.a)) == {"X"}
        assert self.names(self.list_teams(None, self.w.a)) == set()

    # query-assertion-exempt: full requests through the middleware; the team-detail count is a page budget, not a visibility budget
    def test_a_system_admin_sees_every_team(self):
        set_rollout(league="all", area="visibility", mode="on")
        assert self.names(self.list_teams(self.sa, self.w.a)) == {"X", "Y", "Z"}

    # query-assertion-exempt: the list's row comparisons cost no query of their own
    def test_shadow_keeps_the_full_list_and_records_each_row(self):
        set_rollout(league="all", area="visibility", mode="shadow")
        with self.assertLogs("authz.shadow", "WARNING") as logs:
            response = self.list_teams(self.la_a, self.w.a)
        assert self.names(response) == {"X", "Y", "Z"}
        assert any(
            "area=visibility" in line and "legacy=True new=False" in line
            for line in logs.output
        )

    def test_with_the_area_off_the_list_is_full(self):
        set_rollout(league="all", area="visibility", mode="off")
        assert self.names(self.list_teams(self.la_a, self.w.a)) == {"X", "Y", "Z"}

    # query-assertion-exempt: a page budget, not a visibility decision
    def test_without_an_active_league_the_list_is_today(self):
        # no session/header/URL league: a system admin belongs to every league,
        # so no single-league implicit active league applies; there is no
        # league to switch on
        set_rollout(league="all", area="visibility", mode="on")
        self.client.force_login(self.sa)
        pin_request_path_caches()
        response = self.client.get(reverse("teammanager"))
        assert self.names(response) == {"X", "Y", "Z"}

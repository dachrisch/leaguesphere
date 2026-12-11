"""Templates in the kernel (R3-8, D39): who holds ``template.share`` and
which switch decides a template.

A private template belongs to its league (its admin may edit it); an
association template to every league whose current season has a team of that
association; a global one to no league, so only a platform grant reaches it.
A template follows its own league's ``templates`` row, or the platform ``misc``
row when it has none.
"""

from django.test import TestCase

from access import actions as catalogue
from access.policy import can
from access.service.rollout import rollout_mode_for, set_rollout
from access.tests.world import World
from core.authz import OFF, ON, SHADOW
from gameday_designer.models import ScheduleTemplate
from gamedays.models import Association, Season, SeasonLeagueTeam, Team

PRIVATE = ScheduleTemplate.SHARING_PRIVATE
ASSOCIATION = ScheduleTemplate.SHARING_ASSOCIATION
GLOBAL = ScheduleTemplate.SHARING_GLOBAL


class TemplateWorld(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = w = World()
        cls.assoc = Association.objects.create(abbr="P", name="P")
        cls.other_assoc = Association.objects.create(abbr="Q", name="Q")
        Team.objects.filter(pk=w.x.pk).update(association=cls.assoc)
        # an old season of league B held a team of P: not B's current season
        old = Season.objects.create(name="2020")
        row = SeasonLeagueTeam.objects.create(season=old, league=w.b)
        row.teams.add(w.x)
        cls.la_a = w.user_with("la_a", preset="LEAGUE_ADMIN", league=w.a)
        cls.la_b = w.user_with("la_b", preset="LEAGUE_ADMIN", league=w.b)
        cls.sa = w.user_with("sa", preset="SYSTEM_ADMIN")
        cls.tm = w.user_with("tm", preset="TEAM_MANAGER", team=w.x)

    def template(self, sharing, league=None, association=None):
        return ScheduleTemplate(
            name="t", num_teams=4, num_fields=1, sharing=sharing,
            league=league, association=association,
        )  # fmt: skip

    def ask(self, actor, action, template):
        return can(self.w.fresh(actor), action, template)


class TestShare(TemplateWorld):
    def test_a_private_template_is_its_leagues(self):
        mine = self.template(PRIVATE, league=self.w.a)
        with self.assertNumQueries(1):  # the grants
            assert self.ask(self.la_a, "template.share", mine) is True
        with self.assertNumQueries(1):
            assert self.ask(self.la_b, "template.share", mine) is False
        with self.assertNumQueries(1):
            assert self.ask(self.tm, "template.share", mine) is False
        with self.assertNumQueries(1):
            assert self.ask(self.sa, "template.share", mine) is True

    def test_a_private_template_without_a_league_is_the_system_admins(self):
        orphan = self.template(PRIVATE)
        with self.assertNumQueries(1):
            assert self.ask(self.la_a, "template.share", orphan) is False
        with self.assertNumQueries(1):
            assert self.ask(self.sa, "template.share", orphan) is True

    def test_an_association_template_belongs_to_the_associations_leagues(self):
        shared = self.template(ASSOCIATION, league=self.w.b, association=self.assoc)
        # the grants, then the association's leagues (current season only)
        with self.assertNumQueries(2):
            assert self.ask(self.la_a, "template.share", shared) is True
        with self.assertNumQueries(2):
            assert self.ask(self.la_b, "template.share", shared) is False

    def test_an_association_with_no_league_reaches_no_league_admin(self):
        shared = self.template(ASSOCIATION, association=self.other_assoc)
        with self.assertNumQueries(2):
            assert self.ask(self.la_a, "template.share", shared) is False
        none = self.template(ASSOCIATION)
        with self.assertNumQueries(1):  # no association: nothing to look up
            assert self.ask(self.la_a, "template.share", none) is False

    def test_the_association_lookup_is_cached_per_request(self):
        shared = self.template(ASSOCIATION, association=self.assoc)
        actor = self.w.fresh(self.la_a)
        with self.assertNumQueries(2):
            for _ in range(3):
                assert can(actor, "template.share", shared) is True

    def test_a_global_template_is_the_system_admins(self):
        shared = self.template(GLOBAL, league=self.w.a, association=self.assoc)
        with self.assertNumQueries(1):
            assert self.ask(self.la_a, "template.share", shared) is False
        with self.assertNumQueries(1):
            assert self.ask(self.la_a, "template.share_global", shared) is False
        with self.assertNumQueries(1):
            assert self.ask(self.sa, "template.share_global", shared) is True


class TestMockTeams(TemplateWorld):
    def test_mock_teams_are_a_system_admin_action(self):
        assert catalogue.ACTIONS["team.create_mock"].platform
        assert catalogue.ACTION_AREA["team.create_mock"] == "misc"
        with self.assertNumQueries(1):
            assert can(self.w.fresh(self.sa), "team.create_mock") is True
        with self.assertNumQueries(1):
            assert can(self.w.fresh(self.la_a), "team.create_mock") is False


class TestSwitch(TemplateWorld):
    def mode(self, template, action="template.share"):
        return rollout_mode_for(self.w.fresh(self.la_a), action, template, None)

    def test_a_template_follows_its_own_leagues_row(self):
        set_rollout(league=self.w.a, area="templates", mode=ON)
        set_rollout(league=self.w.b, area="templates", mode=SHADOW)
        with self.assertNumQueries(1):  # the rollout rows
            assert self.mode(self.template(PRIVATE, league=self.w.a)) == ON
        # an association template follows its league, not its sharing leagues
        shared = self.template(ASSOCIATION, league=self.w.b, association=self.assoc)
        with self.assertNumQueries(1):
            assert self.mode(shared) == SHADOW

    def test_a_template_without_a_league_follows_the_platform_misc_row(self):
        set_rollout(league=self.w.a, area="templates", mode=ON)
        orphan = self.template(PRIVATE)
        with self.assertNumQueries(1):
            assert self.mode(orphan) == OFF
        set_rollout(league="platform", area="misc", mode=SHADOW)
        with self.assertNumQueries(1):
            assert self.mode(orphan) == SHADOW

    def test_global_sharing_follows_the_platform_misc_row(self):
        set_rollout(league="platform", area="misc", mode=ON)
        shared = self.template(GLOBAL, league=self.w.b)
        with self.assertNumQueries(1):
            assert self.mode(shared, "template.share_global") == ON

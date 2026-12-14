"""R5-2: the roster tables read by grant through ``visible_to(actor)``.

World (``access.tests.world``): league A holds X and Y, league B holds Z, all
in season 2030. A team manager sees its own team, a league admin the teams of
its league in that league's current season (D10/D32 via
``gamedays.service.season``), a system admin every team, everyone else nothing.
A transfer is visible to both sides (D26). The query count follows the actor's
leagues, never the number of teams or players.
"""

from django.contrib.auth.models import User
from django.test import TestCase

from access import actions as catalogue
from access.models import SYSTEM, Grant
from access.tests.world import World
from core.authz import Actor
from gamedays.models import League, Season, SeasonLeagueTeam, Team
from gamedays.service.roster_visibility import visible_team_ids
from passcheck.models import PasscheckVerification
from roster.models import Player, Playerlist, PlayerlistTransfer
from roster.tests.setup_factories.factories_roster import PlayerlistFactory


class TestVisibilityAreaCatalogue(TestCase):
    """The ``visibility`` probe names the catalogue's own area (R5-2).

    ``mode_for`` keys off an action, so R5-2 probes the ``visibility`` area
    through ``gameday.read_draft``. Pin the mapping: if the catalogue moves the
    action, the probe must fail here instead of silently gating nothing.
    """

    # query-assertion-exempt: the query budget is asserted in TestQueryBudget
    def test_the_probe_action_is_the_visibility_area(self):
        assert catalogue.ACTION_AREA["gameday.read_draft"] == "visibility"

    # query-assertion-exempt: the query budget is asserted in TestQueryBudget
    def test_the_reads_it_gates_stay_in_the_rosters_area(self):
        assert catalogue.ACTION_AREA["roster.read"] == "rosters"
        assert catalogue.ACTION_AREA["passcheck.read"] == "rosters"


class _World(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        w = cls.w
        cls.tm_x = w.user_with("tm-x", preset="TEAM_MANAGER", team=w.x)
        cls.tm_y = w.user_with("tm-y", preset="TEAM_MANAGER", team=w.y)
        cls.tm_z = w.user_with("tm-z", preset="TEAM_MANAGER", team=w.z)
        cls.la_a = w.user_with("la-a", preset="LEAGUE_ADMIN", league=w.a)
        cls.la_b = w.user_with("la-b", preset="LEAGUE_ADMIN", league=w.b)
        cls.sa = w.user_with("sa", preset="SYSTEM_ADMIN")
        cls.nobody = Actor(user=User.objects.create_user("nobody"))

        cls.x = PlayerlistFactory(team=w.x)
        cls.y = PlayerlistFactory(team=w.y)
        cls.z = PlayerlistFactory(team=w.z)
        for team in (w.x, w.y, w.z):
            # user=None: the model's legacy default=1 names a user this world
            # does not create (sqlite tolerates the dangling FK, MySQL does not)
            PasscheckVerification.objects.create(
                team=team, gameday=w.gd, user=None, official_name="R"
            )
        # a transfer within A, one A -> B and one B -> A: both sides see theirs
        cls.a_to_a = PlayerlistTransfer.objects.create(current_team=cls.x, new_team=w.y)
        cls.a_to_b = PlayerlistTransfer.objects.create(current_team=cls.x, new_team=w.z)
        cls.b_to_a = PlayerlistTransfer.objects.create(current_team=cls.z, new_team=w.y)

        # a team that only ever played in A, in an older season: A is still its
        # current league (D32: the team's own newest season), so it stays visible
        cls.old_season = Season.objects.create(name="2029")
        cls.old = Team.objects.create(name="Old", description="Old", location="x")
        old_row = SeasonLeagueTeam.objects.create(season=cls.old_season, league=w.a)
        old_row.teams.add(cls.old)
        cls.old_roster = PlayerlistFactory(team=cls.old)


def _team_ids(queryset):
    return set(queryset.values_list("team_id", flat=True))


class TestPlayerlist(_World):
    # query-assertion-exempt: the query budget is asserted in TestQueryBudget
    def test_a_team_manager_sees_only_its_own_team(self):
        assert _team_ids(Playerlist.objects.visible_to(self.tm_x)) == {self.w.x.pk}

    # query-assertion-exempt: the query budget is asserted in TestQueryBudget
    def test_a_league_admin_sees_its_leagues_current_teams(self):
        # A's current teams, including the one that only ever played in A (its
        # own newest season is still in A); the D32 trap is TestMovedTeam
        assert _team_ids(Playerlist.objects.visible_to(self.la_a)) == {
            self.w.x.pk,
            self.w.y.pk,
            self.old.pk,
        }

    # query-assertion-exempt: the query budget is asserted in TestQueryBudget
    def test_another_leagues_admin_gets_nothing_of_a(self):
        assert _team_ids(Playerlist.objects.visible_to(self.la_b)) == {self.w.z.pk}

    # query-assertion-exempt: the query budget is asserted in TestQueryBudget
    def test_a_system_admin_sees_every_team(self):
        assert _team_ids(Playerlist.objects.visible_to(self.sa)) == {
            self.w.x.pk,
            self.w.y.pk,
            self.w.z.pk,
            self.old.pk,
        }

    # query-assertion-exempt: the query budget is asserted in TestQueryBudget
    def test_a_stranger_and_an_anonymous_actor_see_nothing(self):
        assert Playerlist.objects.visible_to(self.nobody).count() == 0
        assert Playerlist.objects.visible_to(Actor()).count() == 0

    # query-assertion-exempt: the query budget is asserted in TestQueryBudget
    def test_a_moodle_only_referee_sees_nothing_here(self):
        # the derived D30 referee right is a pass-check right, not a roster one
        assert (
            Playerlist.objects.visible_to(Actor(official_id=self.w.official.pk)).count()
            == 0
        )


class TestPlayer(_World):
    # query-assertion-exempt: the query budget is asserted in TestQueryBudget
    def test_players_follow_their_team(self):
        assert set(
            Player.objects.visible_to(self.tm_x).values_list(
                "roster_entries__team_id", flat=True
            )
        ) == {self.w.x.pk}
        assert Player.objects.visible_to(self.la_b).count() == 1
        assert Player.objects.visible_to(self.nobody).count() == 0
        assert Player.objects.visible_to(self.sa).count() == 4


class TestPasscheckVerification(_World):
    # query-assertion-exempt: the query budget is asserted in TestQueryBudget
    def test_verifications_follow_their_team(self):
        assert _team_ids(PasscheckVerification.objects.visible_to(self.la_a)) == {
            self.w.x.pk,
            self.w.y.pk,
        }
        assert _team_ids(PasscheckVerification.objects.visible_to(self.la_b)) == {
            self.w.z.pk
        }
        assert PasscheckVerification.objects.visible_to(self.nobody).count() == 0


class TestPlayerlistTransfer(_World):
    def ids(self, actor):
        return set(
            PlayerlistTransfer.objects.visible_to(actor).values_list("pk", flat=True)
        )

    # query-assertion-exempt: the query budget is asserted in TestQueryBudget
    def test_the_giving_side_sees_a_transfer(self):
        assert self.ids(self.tm_x) == {self.a_to_a.pk, self.a_to_b.pk}

    # query-assertion-exempt: the query budget is asserted in TestQueryBudget
    def test_the_receiving_side_sees_a_transfer(self):
        assert self.ids(self.tm_y) == {self.a_to_a.pk, self.b_to_a.pk}
        assert self.ids(self.tm_z) == {self.a_to_b.pk, self.b_to_a.pk}

    # query-assertion-exempt: the query budget is asserted in TestQueryBudget
    def test_a_league_admin_sees_its_leagues_side(self):
        assert self.ids(self.la_a) == {
            self.a_to_a.pk,
            self.a_to_b.pk,
            self.b_to_a.pk,
        }
        # B sees only the transfers with a side in B, never A's internal one
        assert self.ids(self.la_b) == {self.a_to_b.pk, self.b_to_a.pk}

    # query-assertion-exempt: the query budget is asserted in TestQueryBudget
    def test_a_stranger_sees_nothing(self):
        assert self.ids(self.nobody) == set()

    # query-assertion-exempt: the query budget is asserted in TestQueryBudget
    def test_a_system_admin_sees_every_transfer(self):
        assert self.ids(self.sa) == {
            self.a_to_a.pk,
            self.a_to_b.pk,
            self.b_to_a.pk,
        }


class TestMovedTeam(TestCase):
    """D32's trap: a team is visible only to the league of its newest season."""

    @classmethod
    def setUpTestData(cls):
        cls.l1 = League.objects.create(name="L1")
        cls.l2 = League.objects.create(name="L2")
        cls.s23 = Season.objects.create(name="2023")
        cls.s24 = Season.objects.create(name="2024")
        cls.moved = Team.objects.create(name="M", description="M", location="x")
        row = SeasonLeagueTeam.objects.create(season=cls.s23, league=cls.l1)
        row.teams.add(cls.moved)
        row = SeasonLeagueTeam.objects.create(season=cls.s24, league=cls.l2)
        row.teams.add(cls.moved)
        PlayerlistFactory(team=cls.moved)
        user = User.objects.create_user("la-l1")
        Grant.objects.grant(user, preset="LEAGUE_ADMIN", league=cls.l1, by=SYSTEM)
        cls.la_l1 = Actor(user=user)

    # query-assertion-exempt: the budget is asserted in TestQueryBudget
    def test_the_old_league_does_not_see_the_moved_team(self):
        # teams_for(L1, current_season(L1)) still names M; current_league_ids
        # says L2, so the roster and the team manager pages must hide it
        assert visible_team_ids(self.la_l1) == frozenset()
        assert Playerlist.objects.visible_to(self.la_l1).count() == 0


class TestEmptyNewerSeasonRow(TestCase):
    """A newer season row of the league must not hide its old teams."""

    @classmethod
    def setUpTestData(cls):
        cls.league = League.objects.create(name="L")
        old = Season.objects.create(name="2023")
        cls.new = Season.objects.create(name="2024")
        cls.a = Team.objects.create(name="A", description="A", location="x")
        row = SeasonLeagueTeam.objects.create(season=old, league=cls.league)
        row.teams.add(cls.a)
        # the league registers the next season with no teams yet
        SeasonLeagueTeam.objects.create(season=cls.new, league=cls.league)
        user = User.objects.create_user("la-empty-new")
        Grant.objects.grant(user, preset="LEAGUE_ADMIN", league=cls.league, by=SYSTEM)
        cls.la = Actor(user=user)

    # query-assertion-exempt: the budget is asserted in TestQueryBudget
    def test_the_team_keeps_its_current_league(self):
        assert visible_team_ids(self.la) == frozenset({self.a.pk})


class TestQueryBudget(_World):
    """The count follows the actor's leagues, not the number of teams/players."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.la_ab = cls.w.user_with("la-ab", preset="LEAGUE_ADMIN", league=cls.w.a)
        Grant.objects.grant(
            cls.la_ab.user, preset="LEAGUE_ADMIN", league=cls.w.b, by=SYSTEM
        )

    def test_the_helper_costs_grants_plus_one_per_league(self):
        # one grants query, then one current-league query per league
        with self.assertNumQueries(3):
            ids = visible_team_ids(self.w.fresh(self.la_ab))
        assert {self.w.x.pk, self.w.y.pk, self.w.z.pk} <= ids

    def test_an_evaluation_adds_the_querys_own_query(self):
        with self.assertNumQueries(4):
            assert Playerlist.objects.visible_to(self.w.fresh(self.la_ab)).count() == 4

    def test_more_teams_and_players_do_not_add_queries(self):
        for i in range(8):
            team = Team.objects.create(
                name=f"Extra{i}", description=f"Extra{i}", location="x"
            )
            SeasonLeagueTeam.objects.get(
                season=self.w.season, league=self.w.a
            ).teams.add(team)
            PlayerlistFactory(team=team)
        with self.assertNumQueries(4):
            assert Playerlist.objects.visible_to(self.w.fresh(self.la_ab)).count() == 12

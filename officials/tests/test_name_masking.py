"""R3-7: role-driven masking of official names (R38).

``kernel_reveals`` answers ``can(actor, "officials.read_unmasked", game)`` for
a whole page by joins; these tests hold it to ``can()`` game by game for every
kind of actor, keep its queries independent of the number of rows, and pin
what each rollout mode shows and records.
"""

from django.contrib.auth.models import User
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from access import shadow
from access.service.rollout import set_rollout
from access.tests.world import World
from core.authz import ON, SHADOW, Actor, can
from core.serializer_utils import reveals_official_names
from gamedays.models import GameOfficial, Gameinfo
from gamedays.tests.setup_factories.request_caches import pin_request_path_caches
from officials.service.name_masking import (
    ACTION,
    GameRef,
    kernel_reveals,
    kernel_reveals_teams,
    reveal_rows,
    reveal_teams,
)
from officials.urls import OFFICIALS_GAME_OFFICIALS_APPEARANCE_FOR_YEAR


def ref(game: Gameinfo) -> GameRef:
    return GameRef(
        game_id=game.pk,
        gameday_id=game.gameday_id,
        gameday_date=game.gameday.date,
        league_id=game.gameday.league_id,
        officiating_team_id=game.officials_id,
    )


class _World(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        w = cls.w
        w.signup(w.gd)  # the referee: signed up for gd in time
        # and for other_gd only after its date (D43): that one counts nothing
        w.signup(w.other_gd, on_time=False, licensed=False)
        cls.users = {
            "oc": w.user_with("oc", preset="OFFICIALS_COORDINATOR").user,
            "la_a": w.user_with("la_a", preset="LEAGUE_ADMIN", league=w.a).user,
            "la_b": w.user_with("la_b", preset="LEAGUE_ADMIN", league=w.b).user,
            "tm_x": w.user_with("tm_x", preset="TEAM_MANAGER", team=w.x).user,
            "tm_z": w.user_with("tm_z", preset="TEAM_MANAGER", team=w.z).user,
            "plain": User.objects.create_user("plain"),
        }
        cls.games = [w.g1, w.g2, w.g_other, w.g_b]

    def actors(self):
        yield "public", Actor()
        yield "referee", Actor(official_id=self.w.official.pk)
        for name, user in self.users.items():
            yield name, Actor(user=user)


class TestKernelEqualsCan(_World):
    def test_every_actor_kind_row_by_row(self):
        expected_some = {
            "public": set(),
            "referee": {self.w.g1.pk, self.w.g2.pk},  # same gameday (X9)
            "oc": {g.pk for g in self.games},  # everywhere (D38)
            "la_a": {self.w.g1.pk, self.w.g2.pk, self.w.g_other.pk},
            "la_b": {self.w.g_b.pk},
            # x officiates g1 and g_other, plays g2 and g_b (D37)
            "tm_x": {g.pk for g in self.games},
            # z plays g1, g2, g_other; officiates g_b
            "tm_z": {g.pk for g in self.games},
            "plain": set(),
        }
        for name, actor in self.actors():
            joined = kernel_reveals(actor, [ref(g) for g in self.games])
            per_row = {
                g.pk: can(
                    Actor(user=actor.user, official_id=actor.official_id), ACTION, g
                )
                for g in self.games
            }
            assert joined == per_row, name
            assert {pk for pk, shown in joined.items() if shown} == expected_some[
                name
            ], name

    @override_settings(AUTHZ_OFFICIAL_LINK=True)
    def test_a_linked_account_reads_its_officials_gameday(self):
        # R2-2: the user linked to the official acts as that referee
        user = self.users["plain"]
        self.w.official.user = user
        self.w.official.save(update_fields=["user"])
        with self.assertNumQueries(4):  # grants, the link, signups, licences
            joined = kernel_reveals(Actor(user=user), [ref(g) for g in self.games])
        per_row = {g.pk: can(Actor(user=user), ACTION, g) for g in self.games}
        assert joined == per_row
        assert {pk for pk, shown in joined.items() if shown} == {
            self.w.g1.pk,
            self.w.g2.pk,
        }

    def test_queries_do_not_grow_with_the_rows(self):
        w = self.w
        many = [w.g1] + [
            w.game(w.gd, officials=w.y, plays=(w.y, w.z)) for _ in range(49)
        ]
        for name, actor_of, queries in (
            # grants, the games the team plays in
            ("tm_x", lambda: Actor(user=self.users["tm_x"]), 2),
            # the signups, the licences
            ("referee", lambda: Actor(official_id=w.official.pk), 2),
            ("oc", lambda: Actor(user=self.users["oc"]), 1),  # grants
            ("public", Actor, 0),
        ):
            for rows in (many[:1], many):
                with self.assertNumQueries(queries, msg=f"{name} {len(rows)}"):
                    kernel_reveals(actor_of(), [ref(g) for g in rows])


class TestRevealRows(_World):
    def rows(self):
        return {g.pk: ref(g) for g in self.games}

    def test_off_answers_with_legacy_and_asks_no_kernel(self):
        actor = Actor(user=self.users["oc"])
        with self.assertNumQueries(1):  # the rollout rows
            shown = reveal_rows(actor, self.rows(), legacy=lambda key: key == 0)
        assert not any(shown.values())

    def test_on_answers_with_the_kernel_per_league(self):
        set_rollout(league=self.w.a, area="officials", mode=ON)
        actor = Actor(user=self.users["la_a"])
        with self.assertNumQueries(2):  # rollout rows, grants
            shown = reveal_rows(actor, self.rows(), legacy=lambda key: False)
        # league A is on (the kernel unmasks its games), league B still off
        assert shown == {
            self.w.g1.pk: True,
            self.w.g2.pk: True,
            self.w.g_other.pk: True,
            self.w.g_b.pk: False,
        }

    def test_shadow_shows_legacy_and_records_every_row_once(self):
        set_rollout(league="all", area="officials", mode=SHADOW)
        shadow.flush()
        actor = Actor(user=self.users["la_a"])
        with self.assertLogs("authz.shadow", "INFO") as logs:
            with self.assertNumQueries(2):  # rollout rows, grants
                shown = reveal_rows(actor, self.rows(), legacy=lambda key: False)
            shadow.flush()
        assert not any(shown.values())
        disagreements = [line for line in logs.output if "disagreement" in line]
        # league A's three games: the kernel unmasks, legacy does not
        assert len(disagreements) == 3, logs.output
        assert all("kind=widening" in line for line in disagreements)
        counts = [line for line in logs.output if "decisions" in line]
        a, b = self.w.a.pk, self.w.b.pk
        assert any(f"league={a} area=officials n=3" in line for line in counts)
        assert any(f"league={b} area=officials n=1" in line for line in counts)
        assert any("league=* area=officials n=4" in line for line in counts)


class TestShadowNeverBreaks(_World):
    def test_a_failing_kernel_falls_back_to_legacy_in_shadow(self):
        from unittest import mock

        set_rollout(league="all", area="officials", mode=SHADOW)
        actor = Actor(user=self.users["la_a"])
        rows = {g.pk: ref(g) for g in self.games}
        with mock.patch(
            "officials.service.name_masking.kernel_reveals", side_effect=KeyError
        ):
            with self.assertLogs("authz.shadow", "ERROR"):
                with self.assertNumQueries(1):  # the rollout rows
                    shown = reveal_rows(actor, rows, legacy=lambda key: True)
        assert all(shown.values())

    def test_a_failing_kernel_raises_when_a_league_is_on(self):
        from unittest import mock

        set_rollout(league=self.w.a, area="officials", mode=ON)
        actor = Actor(user=self.users["la_a"])
        rows = {g.pk: ref(g) for g in self.games}
        with mock.patch(
            "officials.service.name_masking.kernel_reveals", side_effect=KeyError
        ):
            with self.assertNumQueries(1):  # the rollout rows
                with self.assertRaises(KeyError):
                    reveal_rows(actor, rows, legacy=lambda key: True)


class TestTeamReveals(TestCase):
    """The club page's referee list masks per team with the same kernel rule."""

    @classmethod
    def setUpTestData(cls):
        cls.w = World()
        w = cls.w
        cls.users = {
            "oc": w.user_with("team-oc", preset="OFFICIALS_COORDINATOR").user,
            "la_a": w.user_with("team-la-a", preset="LEAGUE_ADMIN", league=w.a).user,
            "la_b": w.user_with("team-la-b", preset="LEAGUE_ADMIN", league=w.b).user,
            "tm_x": w.user_with("team-tm-x", preset="TEAM_MANAGER", team=w.x).user,
            "cm_a": w.user_with("team-cm-a", preset="CLUB_MANAGER", club=w.club_a).user,
            "plain": User.objects.create_user("team-plain"),
        }
        cls.teams = [w.x, w.y, w.z]

    def actors(self):
        yield "public", Actor()
        for name, user in self.users.items():
            yield name, Actor(user=user)

    @override_settings(AUTHZ_CONTEXT=True)
    def test_kernel_reveals_teams_anonymous_costs_nothing(self):
        leagues = {team.pk: frozenset() for team in self.teams}
        with self.assertNumQueries(0):
            assert kernel_reveals_teams(Actor(), self.teams, leagues) == {
                team.pk: False for team in self.teams
            }

    def test_kernel_equals_can_team_by_team(self):
        set_rollout(league="all", area="officials", mode=ON)
        expected = {
            "public": set(),
            "oc": {self.w.x.pk, self.w.y.pk, self.w.z.pk},
            "la_a": {self.w.x.pk, self.w.y.pk},
            "la_b": {self.w.z.pk},
            "tm_x": {self.w.x.pk},
            "cm_a": {self.w.x.pk, self.w.y.pk},
            "plain": set(),
        }
        for name, actor in self.actors():
            with self.assertNumQueries(0 if actor.is_anonymous else 3):
                shown = reveal_teams(actor, self.teams, legacy=lambda team: False)
            per_team = {
                team.pk: can(
                    Actor(user=actor.user, official_id=actor.official_id),
                    ACTION,
                    team,
                )
                for team in self.teams
            }
            assert shown == per_team, name
            assert {pk for pk, value in shown.items() if value} == expected[name]

    def test_query_count_is_flat_and_anonymous_costs_none(self):
        set_rollout(league="all", area="officials", mode=ON)
        with self.assertNumQueries(0):
            assert reveal_teams(Actor(), self.teams, legacy=lambda team: True) == {
                team.pk: False for team in self.teams
            }
        for name in ("oc", "la_a", "tm_x", "cm_a"):
            user = self.users[name]
            extra = [
                type(self.w.x).objects.create(
                    name=f"{name}-extra-{index}",
                    description=f"{name} extra {index}",
                    location="x",
                    club=self.w.club_a if index % 2 == 0 else self.w.club_b,
                )
                for index in range(5)
            ]
            for teams in (self.teams, self.teams + extra):
                with self.assertNumQueries(3, msg=f"{name} {len(teams)}"):
                    reveal_teams(Actor(user=user), teams, legacy=lambda team: False)

    def test_off_uses_legacy_and_asks_no_kernel(self):
        with self.assertNumQueries(2):  # the team leagues, the rollout rows
            shown = reveal_teams(
                Actor(user=self.users["cm_a"]),
                self.teams,
                legacy=lambda team: team.pk == self.w.x.pk,
            )
        assert shown == {self.w.x.pk: True, self.w.y.pk: False, self.w.z.pk: False}

    def test_on_answers_per_league_and_shadow_records_every_team(self):
        set_rollout(league=self.w.a, area="officials", mode=ON)
        actor = Actor(user=self.users["la_a"])
        shown = reveal_teams(actor, self.teams, legacy=lambda team: False)
        assert shown == {
            self.w.x.pk: True,
            self.w.y.pk: True,
            self.w.z.pk: False,
        }

        set_rollout(league="all", area="officials", mode=SHADOW)
        shadow.flush()
        actor = Actor(user=self.users["cm_a"])
        with self.assertLogs("authz.shadow", "INFO") as logs:
            with self.assertNumQueries(3):  # leagues, rollout rows, grants
                shown = reveal_teams(actor, self.teams, legacy=lambda team: False)
            shadow.flush()
        assert not any(shown.values())
        disagreements = [line for line in logs.output if "disagreement" in line]
        assert len(disagreements) == 2, logs.output
        assert all("kind=widening" in line for line in disagreements)

    def test_a_failing_kernel_falls_back_to_legacy_in_shadow(self):
        from unittest import mock

        set_rollout(league="all", area="officials", mode=SHADOW)
        actor = Actor(user=self.users["cm_a"])
        with mock.patch(
            "officials.service.name_masking.kernel_reveals_teams",
            side_effect=KeyError,
        ):
            with self.assertLogs("authz.shadow", "ERROR"):
                with self.assertNumQueries(2):  # leagues, rollout rows
                    shown = reveal_teams(actor, self.teams, legacy=lambda team: True)
        assert all(shown.values())

    def test_a_failing_kernel_raises_when_a_league_is_on(self):
        from unittest import mock

        set_rollout(league=self.w.a, area="officials", mode=ON)
        actor = Actor(user=self.users["la_a"])
        with mock.patch(
            "officials.service.name_masking.kernel_reveals_teams",
            side_effect=KeyError,
        ):
            with self.assertNumQueries(2):  # leagues, rollout rows
                with self.assertRaises(KeyError):
                    reveal_teams(actor, self.teams, legacy=lambda team: False)


class TestSingleObject(_World):
    def test_anonymous_costs_no_lookup(self):
        with self.assertNumQueries(0):
            assert (
                reveals_official_names(Actor(), self.w.gd, legacy=lambda: True) is False
            )

    def test_off_legacy_on_kernel(self):
        actor = Actor(user=self.users["la_a"])
        with self.assertNumQueries(1):  # the rollout rows
            assert (
                reveals_official_names(actor, self.w.gd, legacy=lambda: False) is False
            )
        set_rollout(league=self.w.a, area="officials", mode=ON)
        actor = Actor(user=self.users["la_a"])
        with self.assertNumQueries(2):  # rollout rows, grants
            assert (
                reveals_official_names(actor, self.w.gd, legacy=lambda: False) is True
            )


class TestEinsaetzeList(_World):
    """The list page masks per game once ``officials`` is on."""

    def setUp(self):
        super().setUp()
        for game in (self.w.g1, self.w.g_b):
            GameOfficial.objects.create(
                gameinfo=game, official=None, name="Maxi Muster", position="Referee"
            )
        self.url = reverse(
            OFFICIALS_GAME_OFFICIALS_APPEARANCE_FOR_YEAR,
            kwargs={"season": self.w.date.year},
        )

    def names(self, user, queries):
        self.client.force_login(user)
        pin_request_path_caches()
        with self.assertNumQueries(queries):
            response = self.client.get(self.url)
        return sorted(row["name"] for row in response.context["object_list"])

    def test_off_masks_for_a_league_admin(self):
        # session, user, rollout rows, the rows (count, years, values), the
        # league menu
        assert self.names(self.users["la_a"], 7) == ["M****M**** ?", "M****M**** ?"]

    def test_on_unmasks_the_league_admins_own_league_only(self):
        set_rollout(league="all", area="officials", mode=ON)
        # + the grants
        assert self.names(self.users["la_a"], 8) == ["M****M**** ?", "Maxi Muster ?"]

    def test_on_the_coordinator_reads_everything(self):
        set_rollout(league="all", area="all", mode=ON)
        assert self.names(self.users["oc"], 8) == ["Maxi Muster ?", "Maxi Muster ?"]


class TestTeamList(_World):
    def test_team_manager_reads_own_team_once_on(self):
        set_rollout(league="all", area="officials", mode=ON)
        request = RequestFactory().get("/")
        request.user = self.users["tm_z"]
        request.session = {}
        from officials.views import _team_reveals

        with self.assertNumQueries(3):  # rollout rows, current leagues, grants
            assert _team_reveals(request, self.w.z) is True
        request = RequestFactory().get("/")
        request.user = self.users["tm_z"]
        request.session = {}
        with self.assertNumQueries(3):
            assert _team_reveals(request, self.w.x) is False

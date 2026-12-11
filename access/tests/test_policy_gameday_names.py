"""R3-7: a team grant reads a gameday's official names when the team has a game
on it (D37): the gameday detail's signed-up referees."""

from django.test import TestCase

from access.tests.world import World
from core.authz import can

ACTION = "officials.read_unmasked"


class TestGamedayNames(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = World()

    def test_a_team_with_a_game_on_the_gameday_reads_its_names(self):
        w = self.w
        # X officiates g1 and plays g2 on gd; Z plays both; on gd_b Z officiates
        for team, gameday, expected in (
            (w.x, w.gd, True),
            (w.z, w.gd, True),
            (w.x, w.gd_b, True),  # X plays g_b in league B
            (w.y, w.other_gd, True),  # Y plays g_other
            (w.z, w.draft, False),  # no game on the draft
        ):
            actor = w.user_with(
                f"tm{team.pk}-{gameday.pk}", preset="TEAM_MANAGER", team=team
            )
            # grants, the gameday's teams
            with self.assertNumQueries(2):
                assert can(actor, ACTION, gameday) is expected, (team, gameday)

    def test_a_scorekeeper_does_not(self):
        w = self.w
        actor = w.user_with("sk", preset="SCOREKEEPER", team=w.x)
        with self.assertNumQueries(1):  # grants: the preset lacks the action
            assert can(actor, ACTION, w.gd) is False

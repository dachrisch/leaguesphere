"""Branch characterization for AutoAssignOfficialsService (moved, N3)."""

from django.contrib.auth.models import User
from django.test import TestCase

from gamedays.models import (
    Gameday,
    GamedayDesignerState,
    Gameinfo,
    Gameresult,
    League,
    Season,
    Team,
)
from gamedays.service.placeholder_team import get_or_create_placeholder_team
from gameday_designer.service.auto_assign_officials_service import (
    AutoAssignOfficialsService,
)


class _Base(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="aa_branch", password="pw")
        self.gameday = Gameday.objects.create(
            name="Auto Assign Branches",
            season=Season.objects.create(name="2026"),
            league=League.objects.create(name="Test"),
            date="2026-07-16",
            start="10:00",
            author=self.user,
            status="DRAFT",
            format="4_1",
        )


class TestAssignFromGameinfosBranches(_Base):
    def setUp(self):
        super().setUp()
        self.teams = [
            Team.objects.create(name=f"Team {i}", description=f"T{i}") for i in range(4)
        ]

    def _game(self, scheduled, standing, home, away, field=1):
        gi = Gameinfo.objects.create(
            gameday=self.gameday,
            scheduled=scheduled,
            field=field,
            stage="Vorrunde",
            standing=standing,
            status="Geplant",
            # Not a team of this gameday: the filler of a NOT NULL column.
            officials=self.teams[3],
        )
        Gameresult.objects.create(gameinfo=gi, team=home, isHome=True)
        Gameresult.objects.create(gameinfo=gi, team=away, isHome=False)
        return gi

    def test_game_with_an_open_slot_stays_open(self):
        t0, t1, t2, _ = self.teams
        self._game("10:00", "A", t0, None)
        g_b = self._game("11:00", "B", t1, t2)

        service = AutoAssignOfficialsService(self.gameday.pk)
        with self.assertNumQueries(5):
            assignments = service.assign()

        # Any team could still get the empty slot of the first game.
        assert assignments == {g_b.pk: t0.pk}
        assert service.open_count == 1

    def test_single_field_fallback_skips_game_when_only_its_own_teams_exist(self):
        t0, t1, _, _ = self.teams
        gi = self._game("10:00", "A", t0, t1)

        with self.assertNumQueries(4):
            assert AutoAssignOfficialsService(self.gameday.pk).assign() == {}

        gi.refresh_from_db()
        assert gi.officials == self.teams[3]  # untouched

    def test_group_stops_when_eligible_referees_run_out(self):
        t0, t1, t2, _ = self.teams
        first = self._game("10:00", "A", t0, t1)
        second = self._game("10:00", "A", t0, t1)
        later = self._game("11:00", "B", t2, t0)

        assignments = AutoAssignOfficialsService(self.gameday.pk).assign()

        assert assignments[first.pk] == t2.pk
        assert second.pk not in assignments
        assert assignments[later.pk] == t1.pk
        second.refresh_from_db()
        assert second.officials == self.teams[3]  # untouched

    def test_placeholder_participant_may_be_anybody(self):
        winner, _ = get_or_create_placeholder_team("Gewinner HF1")
        t0, t1, t2, _ = self.teams
        group_game = self._game("10:00", "A", t0, t1)
        final = self._game("12:00", "P1", winner, t2)
        service = AutoAssignOfficialsService(self.gameday.pk)

        with self.assertNumQueries(5):
            assignments = service.assign()

        assert assignments == {group_game.pk: t2.pk}
        assert service.open_count == 1
        final.refresh_from_db()
        assert final.officials == self.teams[3]  # untouched

    def test_valid_official_is_kept_and_overlapping_games_count_as_busy(self):
        t0, t1, t2, t3 = self.teams
        kept = self._game("10:00", "A", t0, t1)
        kept.officials = t2
        kept.save()
        overlapping = self._game("10:30", "B", t3, None, field=2)

        with self.assertNumQueries(4):
            assignments = AutoAssignOfficialsService(self.gameday.pk).assign()

        assert kept.pk not in assignments
        assert overlapping.pk not in assignments  # t0-t2 are all busy


class TestAssignFromDesignerStateBranches(_Base):
    def _node(self, node_id, standing, home, away, parent="stage-1"):
        return {
            "id": node_id,
            "type": "game",
            "parentId": parent,
            "data": {
                "standing": standing,
                "official": None,
                "homeTeamId": home,
                "awayTeamId": away,
            },
        }

    def _state(self, nodes, team_ids):
        return GamedayDesignerState.objects.create(
            gameday=self.gameday,
            state_data={
                "nodes": [{"id": "field-1", "type": "field", "data": {}}, *nodes],
                "globalTeams": [{"id": t, "label": t.upper()} for t in team_ids],
            },
        )

    def test_missing_team_slot_and_no_free_referee_leaves_game_unassigned(self):
        state = self._state([self._node("g1", "A", "a", None)], ["a"])

        with self.assertNumQueries(3):
            assert AutoAssignOfficialsService(self.gameday.pk).assign() == {}

        state.refresh_from_db()
        assert state.state_data["nodes"][1]["data"]["official"] is None

    def test_games_without_times_on_one_field_run_one_after_the_other(self):
        state = self._state(
            [
                self._node("g1", "A", "a", "b"),
                self._node("g2", "A", "a", "b"),
                self._node("g3", "B", "c", "a", parent="stage-2"),
            ],
            ["a", "b", "c"],
        )

        with self.assertNumQueries(3):
            assignments = AutoAssignOfficialsService(self.gameday.pk).assign()

        assert assignments["g1"] == "c"
        assert assignments["g2"] == "c"  # g1 is over by then
        assert assignments["g3"] == "b"
        state.refresh_from_db()
        nodes = {n["id"]: n for n in state.state_data["nodes"]}
        assert nodes["g1"]["data"]["official"] == {"type": "static", "name": "c"}
        assert nodes["g2"]["data"]["official"] == {"type": "static", "name": "c"}

    def _parallel_groups(self):
        """6 teams, 2 groups, 2 fields, 3 rounds; every auto time persisted."""
        nodes = [
            {"id": f"field-{f}", "type": "field", "data": {"order": f - 1}}
            for f in (1, 2)
        ]
        for f, group in ((1, "a"), (2, "b")):
            nodes.append(
                {
                    "id": f"stage-{group}",
                    "type": "stage",
                    "parentId": f"field-{f}",
                    "data": {"name": f"Gruppe {group}"},
                }
            )
            for i, (home, away) in enumerate(((1, 2), (2, 3), (3, 1))):
                node = self._node(
                    f"{group}-g{i}",
                    f"{group} {i}",
                    f"{group}{home}",
                    f"{group}{away}",
                    parent=f"stage-{group}",
                )
                node["data"]["startTime"] = f"{10 + i}:00"
                node["data"]["duration"] = 50
                nodes.append(node)
        state = self._state([], [f"{g}{i}" for g in "ab" for i in (1, 2, 3)])
        state.state_data["nodes"] = nodes
        state.save()
        return state

    IDLE = {
        "a-g0": "a3",
        "a-g1": "a1",
        "a-g2": "a2",
        "b-g0": "b3",
        "b-g1": "b1",
        "b-g2": "b2",
    }

    def test_idle_team_of_the_group_referees_when_two_fields_run_in_parallel(self):
        self._parallel_groups()
        service = AutoAssignOfficialsService(self.gameday.pk)

        with self.assertNumQueries(3):
            assert service.assign() == self.IDLE
        assert service.open_count == 0

    def test_only_missing_and_clashing_officials_are_replaced(self):
        state = self._parallel_groups()
        nodes = {n["id"]: n for n in state.state_data["nodes"]}
        nodes["a-g0"]["data"]["official"] = {"type": "static", "name": "B3"}  # label
        nodes["b-g0"]["data"]["official"] = "a3"  # bare id of older canvases
        nodes["a-g1"]["data"]["official"] = {"type": "static", "name": "b2"}  # plays
        state.save()

        with self.assertNumQueries(3):
            assignments = AutoAssignOfficialsService(self.gameday.pk).assign()

        assert set(assignments) == set(self.IDLE) - {"a-g0", "b-g0"}
        assert assignments["a-g1"] == "a1"
        state.refresh_from_db()
        nodes = {n["id"]: n for n in state.state_data["nodes"]}
        assert nodes["a-g0"]["data"]["official"] == {"type": "static", "name": "B3"}
        assert nodes["b-g0"]["data"]["official"] == "a3"

    def test_final_is_refereed_by_a_loser_not_by_a_possible_finalist(self):
        nodes = [
            self._node("s1", "HF1", "a", "b"),
            self._node("s2", "HF2", "c", "d"),
            self._node("f", "Finale", None, None),
        ]
        for node, start in zip(nodes, ("10:00", "11:10", "12:20")):
            node["data"]["startTime"] = start
        for slot, match in (("home", "HF1"), ("away", "HF2")):
            nodes[2]["data"][f"{slot}TeamDynamic"] = {
                "type": "winner",
                "matchName": match,
            }
        self._state(nodes, "abcd")

        with self.assertNumQueries(3):
            assignments = AutoAssignOfficialsService(self.gameday.pk).assign()

        assert assignments["f"] == "Verlierer HF1"

    def test_canvas_wins_over_gameinfos_of_an_unlocked_gameday(self):
        self._state([self._node("g1", "A", "a", "b")], "abc")
        team = Team.objects.create(name="Old", description="Old")
        Gameinfo.objects.create(
            gameday=self.gameday,
            scheduled="10:00",
            field=1,
            stage="Vorrunde",
            standing="A",
            officials=team,
        )

        with self.assertNumQueries(3):
            assignments = AutoAssignOfficialsService(self.gameday.pk).assign()

        assert assignments == {"g1": "c"}

    def test_field_count_falls_back_to_the_format_and_then_to_one(self):
        for gameday_format, assigned in (("4_2", 0), ("4_1", 2), ("custom", 2)):
            GamedayDesignerState.objects.all().delete()
            GamedayDesignerState.objects.create(
                gameday=self.gameday,
                state_data={
                    "nodes": [
                        self._node("g1", "A", "a", "b"),
                        self._node("g2", "A", "c", "d"),
                    ],
                    "globalTeams": [{"id": t} for t in "abcd"],
                },
            )
            self.gameday.format = gameday_format
            self.gameday.save()
            service = AutoAssignOfficialsService(self.gameday.pk)
            with self.assertNumQueries(3):
                assert len(service.assign()) == assigned
            assert service.open_count == 2 - assigned

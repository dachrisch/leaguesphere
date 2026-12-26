"""Rules of the referee planner on plain games (no database)."""

from django.test import SimpleTestCase

from gameday_designer.service.officials_planner import (
    OfficialsPlanner,
    PlannedGame,
    static_ref,
)


def _game(game_id, home, away, start=600, field="f1", stage="s", **kwargs):
    participants = [
        static_ref(p) if isinstance(p, str) else p for p in (home, away) if p
    ]
    return PlannedGame(
        id=game_id,
        standing=kwargs.pop("standing", game_id),
        stage=stage,
        group=kwargs.pop("group", ""),
        field=field,
        start=start,
        duration=60,
        participants=participants,
        **kwargs,
    )


def _rank(place, stage, group=None):
    if group:
        return {
            "type": "groupRank",
            "place": place,
            "stageId": stage,
            "groupName": group,
        }
    return {"type": "rank", "place": place, "stageId": stage}


def _winner(match):
    return {"type": "winner", "matchName": match}


def _loser(match):
    return {"type": "loser", "matchName": match}


def _round_robin(name, field, **kwargs):
    pairs = ((1, 2), (2, 3), (3, 1))
    return [
        _game(
            f"{name}{i}",
            f"{name}-{home}",
            f"{name}-{away}",
            start=600 + 60 * i,
            field=field,
            **{"stage": f"stage-{name}", **kwargs},
        )
        for i, (home, away) in enumerate(pairs)
    ]


TEAMS = [f"{g}-{i}" for g in "ab" for i in (1, 2, 3)]


class TestOfficialsPlanner(SimpleTestCase):
    def test_full_gameday_with_playoffs(self):
        games = [
            *_round_robin("a", "f1"),
            *_round_robin("b", "f2"),
            _game("HF1", _rank(1, "stage-a"), _rank(2, "stage-b"), 800, "f1", "po"),
            _game("HF2", _rank(1, "stage-b"), _rank(2, "stage-a"), 800, "f2", "po"),
            _game("P5", _rank(3, "stage-a"), _rank(3, "stage-b"), 860, "f1", "po"),
            _game("P3", _loser("HF1"), _loser("HF2"), 860, "f2", "po"),
            _game("P1", _winner("HF1"), _winner("HF2"), 920, "f1", "po"),
        ]
        planner = OfficialsPlanner(games, TEAMS)

        assigned = planner.plan()

        assert planner.open_count == 0
        assert {k: v["name"] for k, v in assigned.items() if k[0] in "ab"} == {
            "a0": "a-3",
            "a1": "a-1",
            "a2": "a-2",
            "b0": "b-3",
            "b1": "b-1",
            "b2": "b-2",
        }
        # Third-placed teams are out of the semifinals ...
        assert {ref["place"] for ref in (assigned["HF1"], assigned["HF2"])} == {3}
        assert assigned["HF1"] != assigned["HF2"]
        # ... P5 and P3 overlap: only the finalists are free, one for each.
        assert assigned["P5"] in (_winner("HF1"), _winner("HF2"))
        assert assigned["P3"] in (_winner("HF1"), _winner("HF2"))
        assert assigned["P5"] != assigned["P3"]
        assert assigned["P1"]["type"] in ("loser", "rank")

    def test_group_ranks_inside_one_stage(self):
        games = [
            *_round_robin("a", "f1", stage="groups", group="A"),
            *_round_robin("b", "f2", stage="groups", group="B"),
            _game(
                "HF1", _rank(1, "groups", "A"), _rank(2, "groups", "B"), 800, "f1", "po"
            ),
        ]
        assigned = OfficialsPlanner(games, TEAMS).plan()

        assert assigned["HF1"] == _rank(3, "groups", "A")

    def test_unrelated_static_team_is_preferred_over_a_reference(self):
        games = [
            _game("HF1", "a", "b", 600),
            _game("P1", _winner("HF1"), "c", 700),
        ]
        assigned = OfficialsPlanner(games, ["a", "b", "c", "d"]).plan()

        assert assigned["P1"] == static_ref("d")

    def test_reference_with_ambiguous_name_is_not_used(self):
        games = [
            _game("g1", "a", "b", 600, standing="HF"),
            _game("g2", "c", "d", 660, standing="HF"),
            _game("P1", _winner("HF"), _loser("HF"), 800),
        ]
        planner = OfficialsPlanner(games, list("abcd"))

        assert "P1" not in planner.plan()
        assert planner.open_count == 1

    def test_unresolvable_slots_block_every_team(self):
        standing = {"type": "standing", "place": 2, "groupName": "Gruppe 1"}
        cycle = [
            _game("x", _winner("y"), _loser("y"), 600),
            _game("y", _winner("x"), _loser("x"), 700),
        ]
        for games in ([_game("g", standing, _rank(1, "gone"), 800)], cycle):
            planner = OfficialsPlanner(games, ["a"])
            assert planner.plan() == {}
            assert planner.open_count == len(games)

    def test_possibly_clashing_official_is_replaced_or_left_alone(self):
        standing = {"type": "standing", "place": 2, "groupName": "Gruppe 1"}
        games = [
            _game("HF1", "a", "b", 600, official=standing),
            _game("P1", _winner("HF1"), "c", 700, official=static_ref("a")),
        ]
        assigned = OfficialsPlanner(games, list("abc")).plan()
        assert assigned == {"P1": _loser("HF1")}

        games[1].start = None  # HF1 is no longer known to be over
        games[1].official = static_ref("a")
        planner = OfficialsPlanner(games, list("abc"))
        assert planner.plan() == {}
        assert planner.open_count == 1
        assert games[1].official == static_ref("a")

    def test_clash_uses_durations_and_works_past_midnight(self):
        late = _game("g1", "a", "b", 23 * 60 + 30, "f1")
        for start, busy in ((29, True), (30, False)):
            other = _game("g2", "c", "d", start, "f2")
            planner = OfficialsPlanner([late, other], ["a", "b"])
            planner.plan()
            assert (other.official is None) is busy
            late.official = None

    def test_nobody_referees_a_game_with_an_open_slot(self):
        for home in (None, "b"):
            planner = OfficialsPlanner([_game("g", home, None)], ["a"])
            assert planner.plan() == {}
            assert planner.open_count == 1

    def test_same_time_on_one_field_never_shares_the_referee(self):
        games = [_game("g1", "a", "b"), _game("g2", "a", "b")]
        assigned = OfficialsPlanner(games, list("abc")).plan()
        assert assigned == {"g1": static_ref("c")}

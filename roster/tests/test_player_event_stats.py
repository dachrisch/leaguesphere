"""Attribution of scorecard v2 rows to one player (issue #3237).

Pure unit tests: the resolver reads plain dicts, so no database is involved.
"""

from gameevents.service.vocabulary import (
    FIRST_DOWN,
    INTERCEPTION,
    PASS,
    PASS_INCOMPLETE,
    PAT1,
    PAT2,
    RUN,
    SACK,
    SAFETY_2,
    TOUCHDOWN,
)
from roster.service.player_event_stats import PlayerStats, attribute_player

ME = 10
TEAMMATE = 11
OPPONENT = 20

# (gameday, team, jersey) -> player ids. Team 1 is my team, team 2 the opponent.
SNAPSHOT = {
    (1, 1, 7): {ME},
    (1, 1, 12): {TEAMMATE},
    (1, 1, 3): {ME, TEAMMATE},  # duplicate jersey: ambiguous
    (1, 2, 9): {OPPONENT},
}
GAME_TEAMS = {1: (1, 2)}


def row(
    row_id=1,
    game=1,
    gameday=1,
    team=1,
    player=None,
    event=PASS,
    value=0,
    sequence=1,
):
    return {
        "id": row_id,
        "gameinfo_id": game,
        "gameinfo__gameday_id": gameday,
        "team_id": team,
        "player": player,
        "event": event,
        "value": value,
        "sequence": sequence,
    }


def attribute(rows, payloads=None, player=ME, snapshot=SNAPSHOT, game_teams=GAME_TEAMS):
    return attribute_player(player, rows, payloads or {}, snapshot, game_teams)


def test_a_complete_pass_is_a_target_and_a_reception_for_the_receiver():
    result = attribute(
        [row(player=7)], payloads={1: {"complete": True, "yards": 8, "qb": 12}}
    )

    stats = result.totals
    assert (stats.targets, stats.receptions, stats.receiving_yards) == (1, 1, 8)
    # The quarterback is someone else, so none of the passing numbers are mine.
    assert (stats.pass_attempts, stats.pass_completions, stats.pass_yards) == (0, 0, 0)


def test_the_quarterback_reads_the_pass_numbers_from_the_payload():
    result = attribute(
        [row(player=7)],
        payloads={1: {"complete": True, "yards": 8, "qb": 12}},
        player=TEAMMATE,
    )

    stats = result.totals
    assert (stats.pass_attempts, stats.pass_completions, stats.pass_yards) == (1, 1, 8)
    assert (stats.targets, stats.receptions) == (0, 0)


def test_an_incomplete_pass_is_an_attempt_and_a_target_without_a_reception():
    result = attribute(
        [row(player=7, event=PASS_INCOMPLETE)],
        payloads={1: {"complete": False, "yards": 0, "qb": 12}},
    )
    assert (result.totals.targets, result.totals.receptions) == (1, 0)
    assert result.totals.pass_attempts == 0  # the qb is the teammate


def test_a_run_counts_its_attempt_and_yards_for_the_runner():
    result = attribute([row(player=7, event=RUN)], payloads={1: {"yards": 14}})

    assert (result.totals.rush_attempts, result.totals.rush_yards) == (1, 14)
    assert result.totals.points == 0


def test_a_sack_is_a_loss_taken_by_the_quarterback_not_rushing_yards():
    result = attribute([row(player=7, event=SACK)], payloads={1: {"yards": -6}})

    assert (result.totals.sacks_taken, result.totals.sack_yards) == (1, 6)
    assert (result.totals.rush_attempts, result.totals.rush_yards) == (0, 0)


def test_an_interception_counts_for_the_defender_with_its_return():
    result = attribute(
        [row(team=2, player=9, event=INTERCEPTION)],
        payloads={1: {"returnYards": 15, "deadBall": 20}},
        player=OPPONENT,
    )

    assert (result.totals.interceptions, result.totals.interception_yards) == (1, 15)


def test_a_first_down_counts_for_the_named_player():
    result = attribute([row(player=7, event=FIRST_DOWN)])
    assert result.totals.first_downs == 1


def test_a_touchdown_counts_and_scores_its_row_value():
    result = attribute([row(player=7, event=TOUCHDOWN, value=6)])

    assert (result.totals.touchdowns, result.totals.points) == (1, 6)


def test_a_made_one_point_try_counts_and_scores():
    result = attribute([row(player=7, event=PAT1, value=1)])

    assert (result.totals.pat1, result.totals.points) == (1, 1)


def test_a_made_two_point_try_counts_and_scores():
    result = attribute([row(player=7, event=PAT2, value=2)])

    assert (result.totals.pat2, result.totals.points) == (1, 2)


def test_a_defensive_two_point_return_is_not_a_converted_try():
    # usePatFlow.writeDefensiveTry writes pat2 on the defence with
    # {try_defense: true}: the points stand, the try is not converted.
    result = attribute(
        [row(team=2, player=9, event=PAT2, value=2)],
        payloads={1: {"try_defense": True}},
        player=OPPONENT,
    )

    assert (result.totals.pat2, result.totals.pat_missed, result.totals.points) == (
        0,
        0,
        2,
    )


def test_a_missed_try_keeps_its_row_but_scores_nothing():
    result = attribute(
        [row(player=7, event=PAT1, value=0)], payloads={1: {"missed": True, "qb": 12}}
    )

    assert (result.totals.pat1, result.totals.pat_missed, result.totals.points) == (
        0,
        1,
        0,
    )


def test_a_safety_row_that_names_a_player_counts_and_scores():
    # v2 safety rows are team-only, so this pins the row rule (a v1 row can
    # name a player), not a shape scorecard v2 produces.
    result = attribute(
        [row(team=2, player=9, event=SAFETY_2, value=2)], player=OPPONENT
    )

    assert (result.totals.safeties, result.totals.points) == (1, 2)


def test_a_pass_touchdown_credits_the_thrower_and_the_receiver():
    rows = [
        row(row_id=1, player=7),
        row(row_id=2, player=7, event=TOUCHDOWN, value=6),
    ]
    receiver = attribute(rows, payloads={1: {"complete": True, "yards": 20, "qb": 12}})
    thrower = attribute(
        rows, payloads={1: {"complete": True, "yards": 20, "qb": 12}}, player=TEAMMATE
    )

    assert receiver.totals.receiving_touchdowns == 1
    assert receiver.totals.pass_touchdowns == 0
    assert thrower.totals.pass_touchdowns == 1


def test_a_rushing_touchdown_credits_the_runner():
    rows = [
        row(row_id=1, player=7, event=RUN),
        row(row_id=2, player=7, event=TOUCHDOWN, value=6),
    ]
    result = attribute(rows, payloads={1: {"yards": 5}})

    assert result.totals.rush_touchdowns == 1


def test_an_intercepted_pass_is_an_interception_thrown_by_the_quarterback():
    rows = [
        row(row_id=1, event=PASS_INCOMPLETE),
        row(row_id=2, team=2, player=9, event=INTERCEPTION),
    ]
    result = attribute(
        rows, payloads={1: {"complete": False, "qb": 12}}, player=TEAMMATE
    )

    assert result.totals.interceptions_thrown == 1
    assert result.totals.pass_attempts == 1


def test_an_intercepted_pass_counts_across_v2s_two_submissions():
    # scorecard v2 writes the pass in the offence's submission and the
    # interception in the defence's, so the sequences differ.
    rows = [
        row(row_id=1, sequence=5, event=PASS_INCOMPLETE),
        row(row_id=2, team=2, player=9, sequence=6, event=INTERCEPTION),
    ]
    result = attribute(
        rows, payloads={1: {"complete": False, "qb": 12}}, player=TEAMMATE
    )

    assert result.totals.interceptions_thrown == 1
    assert result.totals.pass_attempts == 1


def test_an_interception_without_a_preceding_pass_is_not_thrown_by_a_qb():
    rows = [row(row_id=1, team=2, player=9, sequence=5, event=INTERCEPTION)]
    result = attribute(rows, player=TEAMMATE)

    assert result.totals.interceptions_thrown == 0


def test_a_pass_by_a_teammate_does_not_make_the_interception_his():
    rows = [
        row(row_id=1, sequence=5, event=PASS_INCOMPLETE),
        row(row_id=2, team=2, player=9, sequence=6, event=INTERCEPTION),
    ]
    result = attribute(
        rows, payloads={1: {"complete": False, "qb": 7}}, player=TEAMMATE
    )

    assert result.totals.interceptions_thrown == 0


def test_a_duplicate_jersey_is_excluded_and_reported():
    result = attribute([row(player=3), row(row_id=2, player=3, event=RUN)])

    assert (result.totals.targets, result.totals.rush_attempts) == (0, 0)
    assert len(result.ambiguous) == 1
    note = result.ambiguous[0]
    assert (note.gameday_id, note.team_id, note.jersey, note.count) == (1, 1, 3, 2)


def test_a_jersey_outside_the_snapshot_is_not_attributed():
    result = attribute([row(player=55, event=TOUCHDOWN, value=6)])

    assert (result.totals.touchdowns, result.totals.points) == (0, 0)
    assert result.ambiguous == []


def test_a_tackle_is_credited_to_the_defender_of_the_other_team():
    result = attribute(
        [row(player=7, event=RUN)],
        payloads={1: {"yards": 3, "defense": {"player": 9}}},
        player=OPPONENT,
    )
    assert result.totals.tackles == 1


def test_a_deflection_is_credited_separately():
    result = attribute(
        [row(player=7, event=PASS_INCOMPLETE)],
        payloads={1: {"complete": False, "defense": {"player": 9, "deflection": True}}},
        player=OPPONENT,
    )
    assert (result.totals.deflections, result.totals.tackles) == (1, 0)


def test_a_defense_without_an_opponent_in_the_game_is_ignored():
    result = attribute(
        [row(player=7, event=RUN)],
        payloads={1: {"yards": 3, "defense": {"player": 9}}},
        player=OPPONENT,
        game_teams={},
    )
    assert result.totals.tackles == 0


def test_the_per_game_split_and_the_totals_add_up():
    rows = [
        row(row_id=1, game=1, player=7),
        row(row_id=2, game=2, player=7, event=RUN),
    ]
    result = attribute(
        rows, payloads={1: {"complete": True, "yards": 8}, 2: {"yards": 4}}
    )

    assert result.per_game[1].receptions == 1
    assert result.per_game[2].rush_yards == 4
    assert result.totals.receiving_yards == 8
    assert result.totals.rush_yards == 4


def test_rows_without_a_jersey_are_ignored():
    result = attribute([row(player=None, event=TOUCHDOWN, value=6)])
    assert result.totals.touchdowns == 0


def test_a_bool_jersey_is_not_a_jersey():
    result = attribute([row(player=True, event=TOUCHDOWN, value=6)])
    assert result.totals.touchdowns == 0


def test_rows_of_other_players_are_ignored_per_code():
    rows = [
        row(row_id=1, player=12, event=SACK),
        row(row_id=2, player=12, event=INTERCEPTION),
        row(row_id=3, player=12, event=FIRST_DOWN),
        row(row_id=4, player=12, event=TOUCHDOWN, value=6),
        row(row_id=5, player=12, event=PAT1, value=1),
        row(row_id=6, player=12, event=SAFETY_2, value=2),
    ]
    result = attribute(rows)

    assert result.totals.points == 0
    assert result.totals.interceptions == 0


def test_an_event_outside_the_stat_codes_writes_nothing():
    result = attribute([row(player=7, event="Strafe")])
    assert result.totals == PlayerStats()


def test_garbage_yards_count_as_zero():
    result = attribute(
        [row(player=7, event=RUN), row(row_id=2, player=7, event=SACK)],
        payloads={1: {"yards": "14"}, 2: {"yards": True}},
    )

    assert (result.totals.rush_yards, result.totals.sack_yards) == (0, 0)

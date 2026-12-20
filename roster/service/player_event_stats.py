"""Attribute scorecard v2 events to one player (issue #3237).

An event carries a **jersey number scoped to a team and a gameday**, never a
player id: ``GameEvent.player``/``TeamLog.player`` is the shirt worn that day.
The only honest resolution is the gameday snapshot
(``PlayerlistGameday(gameday, team, gameday_jersey)``) -- the season roster
number can differ from the gameday number, and after a transfer two players can
share one season number.

The meaning of the jersey depends on the event code, so every row is read with
its own rule (see :func:`_apply_row`): a ``pass`` names the receiver while
``payload.qb`` is the thrower, a ``sack`` names the sacked quarterback, an
``interception`` names the defender, and ``payload.defense`` names a defender of
the *other* team. Corrections never reach this module: the caller passes live
``TeamLog`` rows only (``isDeleted=False``), so an undone event is not counted.

Rows are grouped by their submission (``sequence``) for the numbers that
cannot be read from a single row: a touchdown thrown by a pass or scored on a
run. An interception thrown by the quarterback is paired across submissions:
scorecard v2 writes the interception in a second submission (the defence's
rows), so the pass attempt and the interception never share a sequence. The
interception is paired with the preceding pass attempt of the same game, and
only when that pass was thrown by the player and the interception was made by
the opposing team.
"""

from dataclasses import dataclass, field

from gameevents.service.vocabulary import (
    FIRST_DOWN,
    INTERCEPTION,
    PASS,
    PASS_INCOMPLETE,
    PAT1,
    PAT2,
    RUN,
    SACK,
    SAFETY_1,
    SAFETY_2,
    TOUCHDOWN,
)

# Every counter of one player, in display order. ``fields`` keeps the addition
# and the tests exhaustive: a new counter only has to be added here and to
# :class:`PlayerStats`.
STAT_FIELDS = (
    "touchdowns",
    "pat1",
    "pat2",
    "pat_missed",
    "safeties",
    "interceptions",
    "first_downs",
    "points",
    "pass_attempts",
    "pass_completions",
    "pass_yards",
    "pass_touchdowns",
    "interceptions_thrown",
    "sacks_taken",
    "sack_yards",
    "rush_attempts",
    "rush_yards",
    "rush_touchdowns",
    "targets",
    "receptions",
    "receiving_yards",
    "receiving_touchdowns",
    "tackles",
    "deflections",
    "interception_yards",
)


@dataclass
class PlayerStats:
    """One player's counters; the same shape sums a game and the season."""

    touchdowns: int = 0
    pat1: int = 0
    pat2: int = 0
    pat_missed: int = 0
    safeties: int = 0
    interceptions: int = 0
    first_downs: int = 0
    points: int = 0
    pass_attempts: int = 0
    pass_completions: int = 0
    pass_yards: int = 0
    pass_touchdowns: int = 0
    interceptions_thrown: int = 0
    sacks_taken: int = 0
    sack_yards: int = 0
    rush_attempts: int = 0
    rush_yards: int = 0
    rush_touchdowns: int = 0
    targets: int = 0
    receptions: int = 0
    receiving_yards: int = 0
    receiving_touchdowns: int = 0
    tackles: int = 0
    deflections: int = 0
    interception_yards: int = 0

    def add(self, other: "PlayerStats") -> None:
        for name in STAT_FIELDS:
            setattr(self, name, getattr(self, name) + getattr(other, name))


@dataclass
class AmbiguousJersey:
    """A jersey that maps to more than one player in the gameday snapshot."""

    gameday_id: int
    team_id: int
    jersey: int
    count: int = 0


@dataclass
class Attribution:
    """What one player did, summed and per game, plus the excluded ambiguity."""

    totals: PlayerStats = field(default_factory=PlayerStats)
    per_game: dict = field(default_factory=dict)
    ambiguous: list = field(default_factory=list)


def _jersey(value):
    """A jersey number, or ``None`` -- ``bool`` is not a jersey."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _players_at(snapshot, gameday_id, team_id, jersey):
    """The players a jersey could name: empty when the snapshot has no row."""
    if jersey is None or team_id is None or gameday_id is None:
        return frozenset()
    return snapshot.get((gameday_id, team_id, jersey), frozenset())


class _Resolver:
    """Resolve one page's claims and remember the ambiguous jerseys."""

    def __init__(self, player_id, snapshot):
        self.player_id = player_id
        self.snapshot = snapshot
        self.ambiguous = {}

    def matches(self, gameday_id, team_id, jersey) -> bool:
        jersey = _jersey(jersey)
        players = _players_at(self.snapshot, gameday_id, team_id, jersey)
        if len(players) > 1:
            key = (gameday_id, team_id, jersey)
            self.ambiguous[key] = self.ambiguous.get(key, 0) + 1
            return False
        return self.player_id in players


def _other_team(game_teams, game_id, team_id):
    """The opponent of ``team_id`` in the game, or ``None`` when unknown."""
    teams = game_teams.get(game_id, ())
    for candidate in teams:
        if candidate != team_id:
            return candidate
    return None


def _number(payload, key):
    """A payload number as an int (a bool or garbage is no number)."""
    value = payload.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return value


def _apply_row(row, payload, resolver, gameday_id, stats, game_teams):
    """Read one row with its code's rule; return the submission facts.

    The returned dict carries what only the whole submission can answer:
    ``pass``/``run`` (a play of that kind), ``qb`` (the thrower is the player),
    ``runner`` and ``touchdowns`` (one flag per touchdown row: scored by the
    player).
    """
    team_id = row["team_id"]
    event = row["event"]
    facts = {
        "pass": False,
        "run": False,
        "qb": False,
        "runner": False,
        "interception": False,
        "touchdowns": [],
    }
    main = resolver.matches(gameday_id, team_id, row["player"])

    if event in (PASS, PASS_INCOMPLETE):
        facts["pass"] = True
        facts["qb"] = resolver.matches(gameday_id, team_id, payload.get("qb"))
        complete = payload.get("complete") is True
        yards = _number(payload, "yards")
        if facts["qb"]:
            stats.pass_attempts += 1
            stats.pass_completions += int(complete)
            stats.pass_yards += yards
        if main:
            stats.targets += 1
            stats.receptions += int(complete)
            stats.receiving_yards += yards
    elif event == RUN:
        facts["run"] = True
        facts["runner"] = main
        if main:
            stats.rush_attempts += 1
            stats.rush_yards += _number(payload, "yards")
    elif event == SACK:
        if main:
            stats.sacks_taken += 1
            stats.sack_yards += abs(_number(payload, "yards"))
    elif event == INTERCEPTION:
        facts["interception"] = True
        if main:
            stats.interceptions += 1
            stats.interception_yards += _number(payload, "returnYards")
    elif event == FIRST_DOWN:
        if main:
            stats.first_downs += 1
    elif event == TOUCHDOWN:
        facts["touchdowns"].append(main)
        if main:
            stats.touchdowns += 1
            stats.points += row["value"]
    elif event in (PAT1, PAT2):
        if main:
            if payload.get("try_defense") is True:
                # The defence returned a failed try (IFAF R 8-1-1): the two
                # points stand for the defence, but it is not a converted try,
                # so it is neither a made nor a missed attempt.
                stats.points += row["value"]
            elif row["value"] > 0:
                if event == PAT1:
                    stats.pat1 += 1
                else:
                    stats.pat2 += 1
                stats.points += row["value"]
            else:
                stats.pat_missed += 1
    elif event in (SAFETY_1, SAFETY_2):
        # Scorecard v2 writes a safety as a team row without a player, so the
        # jersey names nobody and this counter stays 0 for v2 data; a row that
        # does name a player (v1) still counts.
        if main:
            stats.safeties += 1
            stats.points += row["value"]

    defense = payload.get("defense")
    if isinstance(defense, dict):
        other = _other_team(game_teams, row["gameinfo_id"], team_id)
        if other is not None and resolver.matches(
            gameday_id, other, defense.get("player")
        ):
            if defense.get("deflection") is True:
                stats.deflections += 1
            else:
                stats.tackles += 1
    return facts


def attribute_player(player_id, rows, payloads, snapshot, game_teams) -> Attribution:
    """Sum one player's scorecard contributions over ``rows``.

    ``rows`` are live ``TeamLog`` rows (``isDeleted=False``) as dicts with
    ``id``, ``gameinfo_id``, ``gameinfo__gameday_id``, ``team_id``, ``player``,
    ``event``, ``value`` and ``sequence``. ``payloads`` maps a row id to its
    scorecard v2 event payload; ``snapshot`` maps ``(gameday, team, jersey)``
    to the set of player ids, and ``game_teams`` maps a game to its team ids.
    """
    resolver = _Resolver(player_id, snapshot)
    attribution = Attribution(per_game={})

    submissions = {}
    for row in rows:
        submissions.setdefault((row["gameinfo_id"], row["sequence"]), []).append(row)

    # The last pass attempt per game, for pairing the interception of the
    # defence's second submission with the pass that preceded it: (team, qb).
    last_pass = {}
    for key, submission in sorted(submissions.items()):
        game_id = key[0]
        stats = PlayerStats()
        facts_list = [
            _apply_row(
                row,
                payloads.get(row["id"], {}),
                resolver,
                row["gameinfo__gameday_id"],
                stats,
                game_teams,
            )
            for row in submission
        ]
        has_pass = any(facts["pass"] for facts in facts_list)
        has_run = any(facts["run"] for facts in facts_list)
        qb = any(facts["qb"] for facts in facts_list)
        runner = any(facts["runner"] for facts in facts_list)
        touchdowns = [scored for facts in facts_list for scored in facts["touchdowns"]]
        if has_pass and qb:
            stats.pass_touchdowns += len(touchdowns)
        for row, facts in zip(submission, facts_list):
            if facts["pass"]:
                last_pass[game_id] = (row["team_id"], facts["qb"])
            elif facts["interception"]:
                attempt = last_pass.pop(game_id, None)
                if attempt is not None and attempt[1] and attempt[0] != row["team_id"]:
                    stats.interceptions_thrown += 1
        for scored in touchdowns:
            if has_pass and scored:
                stats.receiving_touchdowns += 1
            if has_run and runner and scored:
                stats.rush_touchdowns += 1

        game_stats = attribution.per_game.setdefault(game_id, PlayerStats())
        game_stats.add(stats)
        attribution.totals.add(stats)

    attribution.ambiguous = [
        AmbiguousJersey(gameday_id=g, team_id=t, jersey=j, count=count)
        for (g, t, j), count in sorted(resolver.ambiguous.items())
    ]
    return attribution

"""Pick a referee team for every game without double-booking anybody.

Python twin of ``src/utils/refAssignment.ts`` (which fills a freshly generated
template in the browser, where officials named by the template win); keep the
rules in sync:

* A referee may neither play in nor referee a game that overlaps in time.
* Games on one field run one after the other, so games without a kick-off time
  only clash when they may be on different fields.
* A playoff slot is a reference ("winner of SF 1", "rank 2 of group A"). A team
  that could still end up in that slot is not a candidate. If no team is safe,
  a reference that is certainly somebody else is used instead ("loser of SF 1"
  for the final, "rank 3 of group A" for a semifinal), else the game stays open.
* An existing official is only replaced when it is missing or clashes.
"""

from collections import defaultdict
from dataclasses import dataclass

DEFAULT_GAME_DURATION = 70  # same as DEFAULT_GAME_DURATION in the designer
MINUTES_PER_DAY = 24 * 60
GAME_REFS = ("winner", "loser")
STAGE_REFS = ("rank", "groupRank")

NO_CLASH, SAME_FIELD, PARALLEL = range(3)


@dataclass
class PlannedGame:
    id: str
    standing: str
    stage: str
    group: str
    field: str | None
    start: int | None  # minutes since midnight
    duration: int
    participants: list[dict]
    official: dict | None = None


def static_ref(team_id) -> dict:
    return {"type": "static", "name": team_id}


def ref_key(ref: dict) -> tuple:
    if ref["type"] == "static":
        return "static", ref.get("name")
    if ref["type"] in GAME_REFS:
        return ref["type"], ref.get("matchName")
    if ref["type"] in STAGE_REFS:
        return "rank", ref.get("stageId"), ref.get("groupName"), ref.get("place")
    return ref["type"], str(sorted(ref.items()))


def clash(a: PlannedGame, b: PlannedGame) -> int:
    same_field = a.field is not None and a.field == b.field
    if a.start is None or b.start is None:
        return NO_CLASH if same_field else PARALLEL
    if (b.start - a.start) % MINUTES_PER_DAY >= a.duration and (
        a.start - b.start
    ) % MINUTES_PER_DAY >= b.duration:
        return NO_CLASH
    return SAME_FIELD if same_field else PARALLEL


class OfficialsPlanner:
    def __init__(self, games: list[PlannedGame], team_ids: list):
        self.games = games
        self.team_ids = team_ids
        self.usage: dict[tuple, int] = defaultdict(int)
        self.assigned: dict[str, dict] = {}
        self.open_count = 0

    def plan(self) -> dict[str, dict]:
        """New officials by game id; ``open_count`` games are left without one."""
        to_assign = []
        for game in self.games:
            if game.official and self._may_keep(game):
                self.usage[ref_key(game.official)] += 1
            else:
                to_assign.append((game, game.official))
                game.official = None

        to_assign.sort(key=lambda item: -1 if item[0].start is None else item[0].start)
        for game, previous in to_assign:
            chosen = self._choose(game)
            if chosen is None:
                game.official = previous  # nothing better to offer: leave as is
                self.open_count += 1
                continue
            game.official = chosen
            self.usage[ref_key(chosen)] += 1
            self.assigned[game.id] = chosen
        return self.assigned

    def _may_keep(self, game: PlannedGame) -> bool:
        if game.official["type"] not in ("static", *GAME_REFS, *STAGE_REFS):
            return True  # not resolvable here, so no proven clash either
        return self._is_free(game.official, game, allow_same_field=True)

    def _choose(self, game: PlannedGame) -> dict | None:
        if len(game.participants) < 2:
            return None  # any team might get the empty slot, so nobody is safe
        mates = {
            ref_key(ref)
            for other in self.games
            if other.stage == game.stage
            for ref in other.participants
        }
        teams = sorted(
            map(static_ref, self.team_ids),
            key=lambda ref: (self.usage[ref_key(ref)], ref_key(ref) not in mates),
        )
        references = sorted(
            self._reference_candidates(game), key=lambda ref: self.usage[ref_key(ref)]
        )
        for candidates, allow_same_field in (
            (teams, False),
            (references, False),
            # Two games on one field cannot really run at the same time, so a
            # wrong kick-off there does not make a team unavailable.
            (teams, True),
        ):
            for ref in candidates:
                if self._is_free(ref, game, allow_same_field):
                    return ref
        return None

    def _is_free(self, ref: dict, game: PlannedGame, allow_same_field: bool) -> bool:
        blocked = list(game.participants)
        for other in self.games:
            if other is game:
                continue
            kind = clash(game, other)
            if kind == NO_CLASH:
                continue
            if other.official:
                blocked.append(other.official)
            if kind == PARALLEL or not allow_same_field:
                blocked.extend(other.participants)
        return not any(self._may_be_same(ref, other) for other in blocked)

    def _reference_candidates(self, game: PlannedGame) -> list[dict]:
        if all(ref["type"] == "static" for ref in game.participants):
            return []
        ranks: dict[tuple, dict] = {}
        for ref in (r for g in self.games for r in g.participants):
            if ref["type"] in STAGE_REFS and self._is_decided(
                self._stage_games(ref), game
            ):
                teams = {
                    ref_key(p)
                    for g in self._stage_games(ref)
                    for p in g.participants
                    if p["type"] == "static"
                }
                for place in range(len(teams), 0, -1):
                    candidate = {**ref, "place": place}
                    ranks.setdefault(ref_key(candidate), candidate)
        finished = [
            g
            for g in self.games
            if len(self._games_named(g.standing)) == 1 and self._is_decided([g], game)
        ]
        return sorted(ranks.values(), key=lambda ref: -ref["place"]) + [
            {"type": outcome, "matchName": g.standing}
            for outcome in ("loser", "winner")
            for g in finished
        ]

    @staticmethod
    def _is_decided(sources: list[PlannedGame], game: PlannedGame) -> bool:
        return bool(sources) and all(
            source.start is not None
            and game.start is not None
            and source.start + source.duration <= game.start
            for source in sources
        )

    def _games_named(self, standing) -> list[PlannedGame]:
        return [g for g in self.games if g.standing == standing]

    def _stage_games(self, ref: dict) -> list[PlannedGame]:
        in_stage = [g for g in self.games if g.stage == ref.get("stageId")]
        in_group = [g for g in in_stage if g.group == ref.get("groupName")]
        return in_group or in_stage

    def _sources(self, ref: dict) -> list[dict]:
        """The slots whose teams ``ref`` may resolve to; empty when unknown."""
        if ref["type"] in GAME_REFS:
            games = self._games_named(ref.get("matchName"))
        elif ref["type"] in STAGE_REFS:
            games = self._stage_games(ref)
        else:
            games = []
        return list({ref_key(p): p for g in games for p in g.participants}.values())

    def _may_be_same(self, a: dict, b: dict, seen: frozenset = frozenset()) -> bool:
        """Whether both slots could turn out to be one team (True if unsure)."""
        if ref_key(a) == ref_key(b):
            return True
        if a["type"] == b["type"] == "static":
            return False
        if self._are_siblings(a, b):
            return False
        # Follow brackets before tables, so ranks of one table still meet.
        ref, other = a, b
        if b["type"] in GAME_REFS or a["type"] == "static":
            ref, other = b, a
        sources = self._sources(ref)
        if not sources or ref_key(ref) in seen:
            return True
        seen = seen | {ref_key(ref)}
        return any(self._may_be_same(source, other, seen) for source in sources)

    def _are_siblings(self, a: dict, b: dict) -> bool:
        """Different outcomes of the same game or table are different teams."""
        if a["type"] in GAME_REFS and b["type"] in GAME_REFS:
            return (
                a.get("matchName") == b.get("matchName")
                and len(self._games_named(a.get("matchName"))) == 1
            )
        return (
            a["type"] == b["type"]
            and a["type"] in STAGE_REFS
            and a.get("stageId") == b.get("stageId")
        )

from django.db.models import Prefetch

from gamedays.models import Gameday, GamedayDesignerState, Gameinfo, Gameresult
from gamedays.models.club import is_dummy_club

# The error type is part of the gamedays hook contract, so the gamedays view
# can catch it without importing this app.
from gamedays.service.designer_hooks import AutoAssignOfficialsError
from gameday_designer.service.canvas_publish_service import CanvasPublishService
from gameday_designer.service.officials_planner import (
    DEFAULT_GAME_DURATION,
    OfficialsPlanner,
    PlannedGame,
    static_ref,
)


def _minutes(value: str | None) -> int | None:
    try:
        hours, minutes = str(value).split(":")[:2]
        return int(hours) * 60 + int(minutes)
    except ValueError:
        return None


class AutoAssignOfficialsService:
    """Fill missing or clashing officials of a draft gameday.

    ``assign`` returns the new assignments; ``open_count`` then says for how
    many games no suitable referee was found.
    """

    def __init__(self, gameday_id: int):
        self.gameday_id = gameday_id
        self.open_count = 0

    def assign(self) -> dict:
        gameday = Gameday.objects.get(pk=self.gameday_id)
        if gameday.status != "DRAFT":
            raise AutoAssignOfficialsError("Gameday must be in DRAFT status")

        # The canvas is what the user sees and what publishing materialises, so
        # it wins over Gameinfo rows left behind by unlocking a gameday.
        state = GamedayDesignerState.objects.filter(gameday=gameday).first()
        nodes = ((state.state_data if state else None) or {}).get("nodes", [])
        if any(node.get("type") == "game" for node in nodes):
            return self._assign_from_designer_state(state, gameday)
        return self._assign_from_gameinfos()

    def _plan(self, games: list[PlannedGame], team_ids: list) -> dict:
        planner = OfficialsPlanner(games, team_ids)
        assignments = planner.plan()
        self.open_count = planner.open_count
        return assignments

    def _assign_from_gameinfos(self) -> dict[int, int]:
        gameinfos = {
            gi.pk: gi
            for gi in Gameinfo.objects.filter(
                gameday_id=self.gameday_id
            ).prefetch_related(
                Prefetch(
                    "gameresult_set",
                    queryset=Gameresult.objects.select_related("team__club"),
                )
            )
        }
        games = []
        team_ids: dict[int, None] = {}
        for gi in gameinfos.values():
            participants = []
            for result in gi.gameresult_set.all():
                if result.team is None:
                    continue
                if result.team.club and is_dummy_club(result.team.club):
                    # "Gewinner HF1": could still become any team
                    participants.append({"type": "placeholder", "name": result.team_id})
                else:
                    participants.append(static_ref(result.team_id))
                    team_ids[result.team_id] = None
            games.append(
                PlannedGame(
                    id=gi.pk,
                    standing=gi.standing,
                    stage=f"{gi.stage}/{gi.standing}",
                    group="",
                    field=str(gi.field),
                    start=_minutes(gi.scheduled),
                    duration=DEFAULT_GAME_DURATION,
                    participants=participants,
                )
            )
        for game in games:
            # The column is NOT NULL, so "no official yet" is a filler team.
            # Only a team of this gameday counts as an assignment worth keeping.
            officials_id = gameinfos[game.id].officials_id
            if officials_id in team_ids:
                game.official = static_ref(officials_id)

        assignments = {}
        for pk, official in self._plan(games, list(team_ids)).items():
            gameinfos[pk].officials_id = assignments[pk] = official["name"]
            gameinfos[pk].save(update_fields=["officials"])
        return assignments

    @staticmethod
    def _format_num_fields(gameday: Gameday) -> int:
        try:
            _teams, fields = gameday.format.split("_")
            return int(fields)
        except ValueError:
            return 1

    def _assign_from_designer_state(self, state, gameday) -> dict[str, str]:
        state_data = state.state_data
        nodes = {n["id"]: n for n in state_data["nodes"]}
        teams = [t for t in state_data.get("globalTeams", []) if t.get("id")]
        id_by_label = {t.get("label"): t["id"] for t in teams}
        team_ids = [t["id"] for t in teams]

        # The gameday's format string goes stale when fields are added or
        # removed on the canvas, so it only helps when there are no field nodes.
        num_fields = sum(1 for n in nodes.values() if n.get("type") == "field")
        single_field = (num_fields or self._format_num_fields(gameday)) <= 1

        games = []
        for node in nodes.values():
            if node.get("type") != "game":
                continue
            data = node["data"]
            stage = nodes.get(node.get("parentId"), {})
            participants = [
                data.get(f"{slot}TeamDynamic")
                or (data.get(f"{slot}TeamId") and static_ref(data[f"{slot}TeamId"]))
                for slot in ("home", "away")
            ]
            official = data.get("official") or None
            if isinstance(official, str):  # older canvases store the bare id
                official = static_ref(official)
            if official and official["type"] == "static":
                name = official["name"]
                official = static_ref(
                    name if name in team_ids else id_by_label.get(name, name)
                )
            games.append(
                PlannedGame(
                    id=node["id"],
                    standing=data.get("standing", ""),
                    stage=node.get("parentId") or "",
                    group=data.get("group") or "",
                    field=(
                        "only"
                        if single_field
                        else data.get("fieldId") or stage.get("parentId")
                    ),
                    start=_minutes(data.get("startTime")),
                    duration=data.get("duration")
                    or stage.get("data", {}).get("defaultGameDuration")
                    or DEFAULT_GAME_DURATION,
                    participants=[p for p in participants if p],
                    official=official,
                )
            )

        assignments = self._plan(games, team_ids)
        for node_id, official in assignments.items():
            nodes[node_id]["data"]["official"] = official
        state.save(update_fields=["state_data"])
        return {
            node_id: official.get("name")
            or CanvasPublishService._format_dynamic_ref(official)
            for node_id, official in assignments.items()
        }

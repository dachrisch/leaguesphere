import json
import pathlib

from django.utils import timezone

from gamedays.models import Team, Gameinfo, Gameresult
from gamedays.service.model_wrapper import GamedayModelWrapper


class UpdateGameEntry:
    def __init__(self, in_dict: dict):
        assert isinstance(in_dict, dict)
        for key, val in in_dict.items():
            if isinstance(val, (list, tuple)):
                setattr(
                    self,
                    key,
                    [UpdateGameEntry(x) if isinstance(x, dict) else x for x in val],
                )
            else:
                setattr(
                    self, key, UpdateGameEntry(val) if isinstance(val, dict) else val
                )

    def __getattr__(self, item):
        try:
            return self.__dict__[item]
        except KeyError:
            return None


class UpdateEntry:
    def __init__(self, entry):
        self.entry = entry
        self.current = -1

    def get_name(self):
        return self.entry["name"]

    def _get_games(self):
        return self.entry["games"]

    def __iter__(self):
        for game in self.entry["games"]:
            yield UpdateGameEntry(game)

    def __next__(self):
        self.current = +1
        if self.current < len(self._get_games()):
            return self.current
        raise StopIteration


GROUP_PREFIX = "Gruppe "


def _rename_groups(data, names):
    """``data`` with every standing that is a key of ``names`` replaced."""
    if isinstance(data, dict):
        return {key: _rename_groups(value, names) for key, value in data.items()}
    if isinstance(data, list):
        return [_rename_groups(value, names) for value in data]
    return names.get(data, data) if isinstance(data, str) else data


class ScheduleUpdate:
    def __init__(self, gameday_id, format):
        self.gameday_id = gameday_id
        self.format = format
        try:
            with open(
                pathlib.Path(__file__).parent
                / "schedules/update_{0}.json".format(format),
                "r",
            ) as f:
                self.data = json.loads(f.read())
        except FileNotFoundError:
            self.data = {}

    def _update_gameresult(self, gi, teamName, is_home):
        team = Team.objects.get(description=teamName)
        gameresult = Gameresult.objects.get(gameinfo=gi, isHome=is_home)
        # Queryset .update() bypasses save(): write only the team so a
        # concurrent result edit keeps its scores and updated_at stays fresh.
        Gameresult.objects.filter(pk=gameresult.pk).update(
            team=team, updated_at=timezone.now()
        )

    def _group_names(self) -> dict:
        """``{"Gruppe 1": "Süd"}`` for a schedule made with league groups.

        The update file knows the groups by number. The games carry the names
        of the league groups, created in the order of the schedule file.
        """
        path = pathlib.Path(__file__).parent / f"schedules/schedule_{self.format}.json"
        planned = [
            game["standing"]
            for field in json.loads(path.read_text(encoding="utf-8"))
            for game in field["games"]
            if game
        ]
        numbered = [
            name for name in dict.fromkeys(planned) if name.startswith(GROUP_PREFIX)
        ]
        actual = Gameinfo.objects.filter(gameday_id=self.gameday_id).order_by("pk")
        named = [
            name
            for name in dict.fromkeys(actual.values_list("standing", flat=True))
            if name not in planned
        ]
        return dict(zip(numbered, named)) if len(numbered) == len(named) else {}

    @staticmethod
    def _entry_team(gmw, entry):
        """The team in a place of one standing, or of several taken together."""
        if entry.aggregate_standings:
            return gmw.get_team_aggregate_by(
                entry.aggregate_standings, entry.aggregate_place, entry.place
            )
        return gmw.get_team_by(entry.place, entry.standing, entry.points)

    @classmethod
    def _team_for(cls, gmw, side):
        """The team (its description) one side of a waiting game refers to."""
        if side.stage:
            return gmw.get_team_by_qualify_for(side.place, side.index)
        if not side.first_match:
            return cls._entry_team(gmw, side)
        candidates = gmw.get_teams_by(side.standing, side.points)
        for entry in side.first_match:
            team = cls._entry_team(gmw, entry)
            if team in candidates:
                return team
        raise LookupError(f"no entry of {side.standing!r} matches {candidates}")

    def update(self):
        gmw = GamedayModelWrapper(self.gameday_id)
        for update_entry in self.data:
            if gmw.is_finished(update_entry["pre_finished"]) and not gmw.is_finished(
                update_entry["name"]
            ):
                if f"{GROUP_PREFIX}1" not in gmw.standings():
                    update_entry = _rename_groups(update_entry, self._group_names())
                entry = UpdateEntry(update_entry)
                qs = Gameinfo.objects.filter(
                    gameday_id=self.gameday_id, standing=entry.get_name()
                )
                game: UpdateGameEntry
                gi: Gameinfo
                for gi, game in zip(qs, entry):
                    home = self._team_for(gmw, game.home)
                    away = self._team_for(gmw, game.away)
                    self._update_gameresult(gi, home, True)
                    self._update_gameresult(gi, away, False)
                    if gmw.is_finished(game.officials.pre_finished):
                        if game.officials.team_name:
                            officialsTeamName = game.officials.team_name
                        elif game.officials.stage:
                            officialsTeamName = gmw.get_team_by_qualify_for(
                                game.officials.place, game.officials.index
                            )
                        else:
                            officialsTeamName = gmw.get_team_by(
                                game.officials.place,
                                game.officials.standing,
                                game.officials.points,
                            )
                        officials = Team.objects.get(description=officialsTeamName)
                        if gi.officials != officials:
                            gi.officials = officials
                            # Never save the whole stale row: it carries the
                            # status read before another game finished.
                            Gameinfo.objects.filter(pk=gi.pk).update(
                                officials=officials, updated_at=timezone.now()
                            )

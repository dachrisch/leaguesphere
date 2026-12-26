import datetime
from dataclasses import dataclass
from typing import Mapping, Any, cast

from gameevents.service.result import record_result_correction
from gamedays.service import schedule_strategies
from gamedays.service.game_status import release_lock_if_planned
from gamedays.service.gameday_status import advance_gameday_status
from gamedays.models import Gameinfo, Gameday, Gameresult, Team
from gamedays.service.wrapper.gameinfo_wrapper import GameinfoWrapper
from gamedays.service.wrapper.gameresult_wrapper import GameresultWrapper

SCORE_FIELDS = ("fh_home", "sh_home", "fh_away", "sh_away")


@dataclass
class GameinfoFormData:
    home: Team
    away: Team
    field: str
    officials: Team
    scheduled: datetime.time
    game_started: datetime.time | None
    game_halftime: datetime.time | None
    game_finished: datetime.time | None
    standing: str
    delete: bool
    fh_home: int | None
    sh_home: int | None
    fh_away: int | None
    sh_away: int | None

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "GameinfoFormData":
        return cls(
            home=cast(Team, data["home"]),
            away=cast(Team, data["away"]),
            field=str(data["field"]),
            officials=cast(Team, data["officials"]),
            scheduled=cast(datetime.time, data["scheduled"]),
            game_started=cast(datetime.time, data["gameStarted"]),
            game_halftime=cast(datetime.time, data["gameHalftime"]),
            game_finished=cast(datetime.time, data["gameFinished"]),
            standing=str(data["standing"]),
            delete=bool(data["DELETE"]),
            fh_home=cls._to_int_or_none(data["fh_home"]),
            sh_home=cls._to_int_or_none(data["sh_home"]),
            fh_away=cls._to_int_or_none(data["fh_away"]),
            sh_away=cls._to_int_or_none(data["sh_away"]),
        )

    @classmethod
    def _to_int_or_none(cls, value):
        try:
            return int(value)
        except (TypeError, ValueError):
            return None


class GamedayFormService:
    def __init__(self, gameday: Gameday):
        self.gameday = gameday

    def update_schedule(self, forms, *, author) -> None:
        """Save the changed games of an edited schedule.

        A corrected score is also recorded in the game's event log, like the
        result API does (``result_update_service``): the feed and the
        liveticker serve the log's score, not ``Gameresult``. Must run in a
        transaction.
        """
        changed = [form for form in forms if form.has_changed()]
        before = self._lock_scores([form.instance.pk for form in changed])
        rescored = []
        for form in changed:
            game = form.instance
            stored = before.get(game.pk)
            self.handle_gameinfo_and_gameresult(form.cleaned_data, game)
            if form.cleaned_data["DELETE"]:
                continue
            if self._scores(form.cleaned_data) == stored:
                continue
            if stored is not None:  # a new game has no log to correct
                record_result_correction(game, author=author)
            if game.status == Gameinfo.STATUS_COMPLETED:
                rescored.append(game)
        # Saving a game moved the bracket on with the old score. Not before all
        # rows are saved: a later game's row still holds the old teams.
        for game in rescored:
            schedule_strategies.resolve(game)
        if any(self._has_score(form.cleaned_data) for form in changed):
            advance_gameday_status(self.gameday.pk)

    @staticmethod
    def _has_score(data: Mapping[str, Any]) -> bool:
        return not data["DELETE"] and any(
            data.get(name) is not None for name in SCORE_FIELDS
        )

    @staticmethod
    def _lock_scores(game_ids) -> dict[int, dict[str, int]]:
        """The games' stored scores, locked in the order every result writer
        uses (Gameresult, then Gameinfo). Taken before the transaction's first
        plain read, so a correction does not reuse the seq of a submission
        that committed while we waited."""
        results = list(
            Gameresult.objects.select_for_update()
            .filter(gameinfo__in=game_ids)
            .order_by("pk")
        )
        games = Gameinfo.objects.select_for_update().filter(pk__in=game_ids)
        scores = {game.pk: GamedayFormService._scores({}) for game in games}
        for result in results:
            side = "home" if result.isHome else "away"
            scores[result.gameinfo_id][f"fh_{side}"] = result.fh or 0
            scores[result.gameinfo_id][f"sh_{side}"] = result.sh or 0
        return scores

    @staticmethod
    def _scores(data: Mapping[str, Any]) -> dict[str, int]:
        return {name: data.get(name) or 0 for name in SCORE_FIELDS}

    def handle_gameinfo_and_gameresult(
        self, gameinfo_form_dict: dict, gameinfo: Gameinfo
    ):
        gameinfo_form = GameinfoFormData.from_mapping(gameinfo_form_dict)
        if gameinfo_form.delete:
            gameinfo.delete()
            return
        self._update_gameinfo(gameinfo, gameinfo_form)
        # a game put back to "Geplant" is free for every device again (R3-4)
        release_lock_if_planned(gameinfo)
        self._create_gameresult_entries(gameinfo, gameinfo_form)

    def _update_gameinfo(
        self, gameinfo: Gameinfo, gameinfo_form: GameinfoFormData
    ) -> GameinfoFormData:
        gameinfo_wrapper = GameinfoWrapper.from_instance(gameinfo)
        gameinfo_wrapper.update_gameday(self.gameday)
        gameinfo_wrapper.update_standing(gameinfo_form.standing)
        return gameinfo_form

    # noinspection PyMethodMayBeStatic
    def _create_gameresult_entries(
        self, gameinfo: Gameinfo, gameinfo_form: GameinfoFormData
    ) -> None:
        gameresult_wrapper = GameresultWrapper(gameinfo)
        gameresult_wrapper.create(
            team=gameinfo_form.home,
            fh=gameinfo_form.fh_home,
            sh=gameinfo_form.sh_home,
            pa=self._calc_points_against(gameinfo_form.fh_away, gameinfo_form.sh_away),
            is_home=True,
        )
        gameresult_wrapper.create(
            team=gameinfo_form.away,
            fh=gameinfo_form.fh_away,
            sh=gameinfo_form.sh_away,
            pa=self._calc_points_against(gameinfo_form.fh_home, gameinfo_form.sh_home),
            is_home=False,
        )

    # noinspection PyMethodMayBeStatic
    @staticmethod
    def _calc_points_against(
        first_half: int | None, second_half: int | None
    ) -> int | None:
        if first_half is None:
            return None
        if second_half is None:
            return first_half
        return first_half + second_half

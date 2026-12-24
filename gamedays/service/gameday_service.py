import logging
from abc import ABC, abstractmethod
from types import SimpleNamespace

import pandas as pd
from django.utils.html import escape, format_html
from django.utils.translation import gettext, gettext_noop

from core.html import escape_cell

from gamedays.constants import LEAGUE_GAMEDAY_GAME_DETAIL
from gamedays.service.placeholder_service import GamedayPlaceholderService
from core.url_service import UrlService

logger = logging.getLogger(__name__)

from gameevents.service.vocabulary import (
    FIELD_POSITION,
    OVERTIME_START,
    PASS_INCOMPLETE,
    PAT1,
    PAT2,
    PENALTY,
)
from gamedays.forms import SCHEDULE_CUSTOM_CHOICE_C, GamedayGaminfoFieldsAndGroupsForm
from gamedays.models import (
    Gameinfo,
    Gameday,
    Gameresult,
    TeamCategory,
    TeamLog,
    GameSetup,
)
from gamedays.service.fan_display import resolve_fan_displays
from gamedays.service.team_name_history import (
    history_by_team_ids,
    team_name_as_of_rows,
)
from gamedays.service.gameday_settings import (
    ID_AWAY,
    SCHEDULED,
    FIELD,
    OFFICIALS_NAME,
    STAGE,
    STANDING,
    HOME,
    POINTS_HOME,
    POINTS_AWAY,
    AWAY,
    STATUS,
    ID_HOME,
    OFFICIALS,
    TEAM_DESCRIPTION,
    PF,
    PA,
    DIFF,
    DFFL,
    GAMEINFO_ID,
    FINISHED,
    CLOCK,
    TIMEOUT,
    GAME_START,
    SECOND_HALF_START,
    OVERTIME,
    GAME_END,
    WIN_POINTS,
    ID,
)
from gamedays.service.model_wrapper import GamedayModelWrapper

EMPTY_DATA = "[]"


def _text_or_empty(value):
    """A DataFrame cell as text: NaN/None become "" (never the string "nan")."""
    return "" if value is None or pd.isna(value) else str(value)


def _category_label(value):
    """The translated badge for a stored category value, "" when unset."""
    return dict(TeamCategory.choices).get(_text_or_empty(value), "")


def _row_team(row):
    """A lightweight team object for the shared fan-display resolver."""
    club_id = row["team__club_id"]
    if club_id is None or pd.isna(club_id):
        club = None
        club_id = None
    else:
        club = SimpleNamespace(
            name=_text_or_empty(row["team__club__name"]),
            display_name=_text_or_empty(row["team__club__display_name"]),
        )
    is_sg = row["team__is_sg"]
    return SimpleNamespace(
        pk=row["team"],
        description=_text_or_empty(row["team__description"]),
        display_name=_text_or_empty(row["team__display_name"]),
        is_sg=bool(is_sg) if not pd.isna(is_sg) else False,
        club_id=club_id,
        club=club,
        category=_text_or_empty(row["team__category"]),
    )


def _fan_side(team, display):
    if team is None or display is None:
        return "", ""
    name = display.name
    if display.suffix:
        name = f"{name} {display.suffix}"
    return name, display.badge


TABLE_HEADERS = {
    DFFL: gettext_noop("DFFL-Punkte"),
    STANDING: gettext_noop("Gruppe"),
    TEAM_DESCRIPTION: gettext_noop("Team"),
    WIN_POINTS: gettext_noop("Punkte"),
    PF: gettext_noop("PF"),
    PA: gettext_noop("PA"),
    DIFF: gettext_noop("+/-"),
}

SCHEDULE_TABLE_HEADERS = {
    SCHEDULED: gettext_noop("Start"),
    FIELD: gettext_noop("Feld"),
    HOME: gettext_noop("Heim"),
    POINTS_HOME: gettext_noop("Pkt"),
    POINTS_AWAY: gettext_noop("Pkt"),
    AWAY: gettext_noop("Gast"),
    OFFICIALS_NAME: gettext_noop("Officials"),
    STANDING: gettext_noop("Platz"),
    STAGE: gettext_noop("Runde"),
    STATUS: gettext_noop("Status"),
    GAMEINFO_ID: gettext_noop("Rückblick"),
}

# Display labels for stored values. A TeamLog event keeps its wire name and a
# Gameinfo status keeps its stored value, so only the rendered text is
# translated: the German catalogs repeat the stored wording byte for byte.
# The ``gettext_noop`` entries are what makemessages extracts; the lookups
# below translate them in the request's language.
_EVENT_LABEL_KEYS = {
    PAT1: gettext_noop("gamedays.event.pat1"),
    PAT2: gettext_noop("gamedays.event.pat2"),
    PENALTY: gettext_noop("gamedays.event.penalty"),
    CLOCK: gettext_noop("gamedays.event.clock"),
    TIMEOUT: gettext_noop("gamedays.event.timeout"),
    GAME_START: gettext_noop("gamedays.event.game_start"),
    SECOND_HALF_START: gettext_noop("gamedays.event.second_half_start"),
    OVERTIME_START: gettext_noop("gamedays.event.overtime_start"),
    GAME_END: gettext_noop("gamedays.event.game_end"),
    PASS_INCOMPLETE: gettext_noop("gamedays.event.pass_incomplete"),
    FIELD_POSITION: gettext_noop("gamedays.event.field_position"),
}

_STATUS_LABEL_KEYS = {
    Gameinfo.STATUS_DRAFT: gettext_noop("DRAFT"),
    Gameinfo.STATUS_PUBLISHED: gettext_noop("Geplant"),
    Gameinfo.STATUS_IN_PROGRESS: gettext_noop("Gestartet"),
    "1. Halbzeit": gettext_noop("1. Halbzeit"),
    "2. Halbzeit": gettext_noop("2. Halbzeit"),
    FINISHED: gettext_noop("beendet"),
}


def event_label(event):
    """The translated display label of a stored TeamLog event name."""
    key = _EVENT_LABEL_KEYS.get(event)
    return gettext(key) if key else event


def status_label(status):
    """The translated display label of a stored Gameinfo status."""
    key = _STATUS_LABEL_KEYS.get(status)
    return gettext(key) if key else status


class HtmlAndJsonRendering(ABC):
    @abstractmethod
    def to_html(self, *args, **kwargs):
        raise NotImplementedError

    @abstractmethod
    def to_json(self, *args, **kwargs):
        raise NotImplementedError


class EmptySchedule(HtmlAndJsonRendering):
    def to_html(self, *args, **kwargs):
        return "None"

    def to_json(self, *args, **kwargs):
        return EMPTY_DATA


class EmptyQualifyTable(HtmlAndJsonRendering):
    def to_html(self, *args, **kwargs):
        return None

    def to_json(self, *args, **kwargs):
        return EMPTY_DATA


class EmptyFinalTable(HtmlAndJsonRendering):
    def to_html(self, *args, **kwargs):
        return gettext(
            "Abschlusstabelle wird berechnet, sobald alle Spiele beendet sind."
        )

    def to_json(self, *args, **kwargs):
        return EMPTY_DATA


class EmptyFinalTableMainRound(HtmlAndJsonRendering):
    def to_html(self, *args, **kwargs):
        return gettext(
            "Abschlusstabelle wird nicht berechnet, da es keine Playoffs gibt."
        )

    def to_json(self, *args, **kwargs):
        return EMPTY_DATA


class EmptyOffenseStatisticTable(HtmlAndJsonRendering):
    def to_html(self, *args, **kwargs):
        return gettext("Offense Statistiken sind nach dem 1. Spiel verfügbar.")

    def to_json(self, *args, **kwargs):
        return EMPTY_DATA


class EmptyDefenseStatisticTable(HtmlAndJsonRendering):
    def to_html(self, *args, **kwargs):
        return gettext("Defense Statistiken sind nach dem 1. Spiel verfügbar.")

    def to_json(self, *args, **kwargs):
        return EMPTY_DATA


class EmptyPasscheckDetailsTable:
    def to_html(self, *args, **kwargs):
        return "Empty Gameday Passcheck Details Table"

    def to_json(self, *args, **kwargs):
        return EMPTY_DATA


class EventsTableError:
    """Marker for when events table cannot be generated due to data inconsistency"""

    def __init__(
        self, home_team: str, away_team: str, events_teams: list, game_id: int
    ):
        self.home_team = home_team
        self.away_team = away_team
        self.events_teams = events_teams  # teams that actually appear in events
        self.game_id = game_id
        self.error_message = self._build_message()

    def _build_message(self) -> str:
        """Build a user-friendly error message"""
        # Rendered with |safe, and nothing escapes on the way there.
        home_team = escape(self.home_team)
        away_team = escape(self.away_team)
        expected = f"{home_team} vs {away_team}"

        # Filter out None/NaN values
        valid_teams = [
            escape(str(t))
            for t in self.events_teams
            if t is not None and str(t) != "nan"
        ]

        if not valid_teams:
            return gettext(
                "Ereignisdaten für dieses Spiel sind nicht verfügbar. "
                "Bitte kontaktieren Sie den Support."
            )

        actual = ", ".join(valid_teams)

        if set(valid_teams) == {home_team, away_team}:
            return gettext(
                "Ereignisdaten für dieses Spiel sind inkonsistent. "
                "Erwartet: %(expected)s, Gefunden: %(actual)s"
            ) % {"expected": expected, "actual": actual}

        return gettext(
            "Ereignisdaten für dieses Spiel sind inkonsistent. "
            "Erwartet: %(expected)s, Gefunden: %(actual)s. "
            "Bitte kontaktieren Sie den Support."
        ) % {"expected": expected, "actual": actual}

    def to_html(self, **kwargs) -> str:
        """Return HTML representation (matches DataFrame.to_html() interface)"""
        return self.error_message


class EmptyGamedayService:
    def get_schedule(self, *args, **kwargs):
        return EmptySchedule()

    def get_schedule_data(self, *args, **kwargs):
        return EmptySchedule()

    def get_games_to_whistle(self, *args, **kwargs):
        return EmptySchedule()

    def get_qualify_table(self):
        return EmptyQualifyTable()

    def get_final_table(self):
        return EmptyFinalTable()

    def get_offense_player_statistics_table(self):
        return EmptyOffenseStatisticTable()

    def get_defense_player_statistic_table(self):
        return EmptyDefenseStatisticTable()

    @staticmethod
    def get_resolved_designer_data(gameday_pk):
        gameday = Gameday.objects.get(pk=gameday_pk)
        return gameday.designer_data or {"nodes": [], "edges": []}


class GamedayService:
    @classmethod
    def create(cls, gameday_pk):
        try:
            return cls(gameday_pk)
        except Gameinfo.DoesNotExist:
            return EmptyGamedayService()

    def __init__(self, pk):
        self.gmw = GamedayModelWrapper(pk)
        self.gameday_pk = pk

    def get_schedule_data(self):
        """Canonical schedule DataFrame with stable keys, free of display
        transformations (no German header rename, no HTML/formatting). This is
        the payload source for JSON APIs."""
        schedule = self.gmw.get_schedule()
        columns = [
            ID,
            SCHEDULED,
            FIELD,
            HOME,
            POINTS_HOME,
            POINTS_AWAY,
            AWAY,
            OFFICIALS_NAME,
            STANDING,
            STAGE,
            STATUS,
            GAMEINFO_ID,
        ]
        return schedule[columns]

    def get_schedule(self):
        schedule = self.get_schedule_data()
        # Rendered with escape=False to keep the officials <i> markup, so
        # every other free-text column is escaped by hand here.
        for column in (FIELD, HOME, AWAY, STANDING, STAGE, STATUS):
            schedule[column] = schedule[column].apply(escape_cell)
        schedule[OFFICIALS_NAME] = schedule[OFFICIALS_NAME].apply(
            lambda name: format_html("<i>{}</i>", name)
        )
        schedule[SCHEDULED] = pd.to_datetime(
            schedule[SCHEDULED], format="%H:%M:%S"
        ).dt.strftime("%H:%M")
        schedule[GAMEINFO_ID] = schedule.apply(
            lambda x: (
                self._get_game_detail_button(self.gameday_pk, x.gameinfo)
                if x[STATUS] == FINISHED
                else ""
            ),
            axis=1,
        )
        # The stored status stays the data the comparisons above use; only the
        # cell the user reads is translated.
        schedule[STATUS] = schedule[STATUS].apply(status_label)
        schedule = schedule.rename(
            columns={
                column: gettext(header)
                for column, header in SCHEDULE_TABLE_HEADERS.items()
            }
        )
        return schedule

    def get_qualify_table(self):
        qualify_table = self.gmw.get_qualify_table()
        if isinstance(qualify_table, str) and qualify_table == "":
            return EmptyQualifyTable()
        return qualify_table

    def get_final_table(self):
        final_table = self.gmw.get_final_table()
        if final_table is None:
            return EmptyFinalTableMainRound()
        elif final_table.empty:
            return EmptyFinalTable()
        return final_table

    def get_games_to_whistle(self, team):
        if team == "*":
            team = ""
        games_to_whistle = self.gmw.get_games_to_whistle(team)
        columns = [
            SCHEDULED,
            FIELD,
            OFFICIALS,
            OFFICIALS_NAME,
            STAGE,
            STANDING,
            HOME,
            POINTS_HOME,
            POINTS_AWAY,
            AWAY,
            STATUS,
            ID_HOME,
            ID_AWAY,
            "id",
        ]
        games_to_whistle = games_to_whistle[columns]
        games_to_whistle = games_to_whistle.rename(
            columns={OFFICIALS: "officialsId", OFFICIALS_NAME: OFFICIALS}
        )
        return games_to_whistle

    def get_offense_player_statistics_table(self):
        return self.gmw.get_offense_player_statistics_table()

    def get_defense_player_statistic_table(self):
        return self.gmw.get_defense_statistic_table()

    @staticmethod
    def update_format(gameday, data):
        if (
            data.get(GamedayGaminfoFieldsAndGroupsForm.FORMAT_C)
            == SCHEDULE_CUSTOM_CHOICE_C
        ):
            gameday.format = f"{gameday.league.name}_Gruppen{data[GamedayGaminfoFieldsAndGroupsForm.NUMBER_GROUPS_C]}_Felder{data[GamedayGaminfoFieldsAndGroupsForm.NUMBER_FIELDS_C]}"
        else:
            gameday.format = data.get(GamedayGaminfoFieldsAndGroupsForm.FORMAT_C)
        gameday.save()

    @staticmethod
    def _get_game_detail_button(gameday_pk: int, gameinfo_id: int):
        absolute_url = UrlService.build_absolute_url(
            LEAGUE_GAMEDAY_GAME_DETAIL,
            kwargs={"gameday_pk": gameday_pk, "pk": gameinfo_id},
        )

        return format_html(
            """<a href="{}" target="_top" class="btn btn-primary">{}<i class="bi bi-chevron-right" aria-hidden="true"></i></a>""",
            absolute_url,
            gettext("Zum Spiel"),
        )


class EmptySplitScoreTable:
    @staticmethod
    def to_html(*args, **kwargs):
        return gettext("Leider gibt es keine Daten.")

    @staticmethod
    def to_json(*args, **kwargs):
        return EMPTY_DATA


class EmptyEventsTable:
    @staticmethod
    def to_html(*args, **kwargs):
        return gettext("Leider gibt es keine Daten.")

    @staticmethod
    def to_json(*args, **kwargs):
        return EMPTY_DATA


class EmptyGamedayGameService:
    @staticmethod
    def get_split_score_table() -> (pd.DataFrame, bool):
        return EmptySplitScoreTable, True

    @staticmethod
    def get_events_table() -> pd.DataFrame:
        return EmptyEventsTable


class GamedayGameService:
    @classmethod
    def create(cls, game_pk):
        try:
            return cls(game_pk)
        except Gameinfo.DoesNotExist:
            return EmptyGamedayGameService

    def __init__(self, pk):
        self.game = Gameinfo.objects.select_related("gameday").get(pk=pk)
        self.gameresult = pd.DataFrame(
            Gameresult.objects.filter(gameinfo=pk)
            .order_by("isHome")
            .values(
                "team__description",
                "team",
                "team__display_name",
                "team__club__name",
                "team__club__display_name",
                "team__club_id",
                "team__is_sg",
                "team__category",
                "isHome",
            )
        )

        self.events = pd.DataFrame(
            TeamLog.objects.filter(gameinfo=self.game.pk)
            .exclude(isDeleted=True)
            .order_by("created_time")
            .values(*[x.name for x in TeamLog._meta.local_fields], "team__description")
        )
        self._apply_historical_names()

        self.events_ready = False

        if len(self.events) > 0:
            self.events_ready = True
            self.events = self._prepare_team_logs()

        self.home_team_name = "Home Team"
        self.home_team_id = 0
        self._home_team_display = None
        self.home_team_club = ""
        self.home_team_category = ""
        self.away_team_name = "Away Team"
        self.away_team_id = 0
        self._away_team_display = None
        self.away_team_club = ""
        self.away_team_category = ""

        if len(self.gameresult) > 0:

            placeholder_service = GamedayPlaceholderService(self.game.gameday_id)

            home_rows = self.gameresult[self.gameresult["isHome"] == True]
            away_rows = self.gameresult[self.gameresult["isHome"] == False]

            if not home_rows.empty:
                home_row = home_rows.iloc[0]
                self.home_team_id = home_row["team"]
                self.home_team_name = home_row["team__description"]
                self.home_team_club = _text_or_empty(
                    home_row["team__club__display_name"]
                ) or _text_or_empty(home_row["team__club__name"])
                self.home_team_category = _category_label(home_row["team__category"])
                if pd.isna(self.home_team_name) or self.home_team_name is None:
                    self.home_team_name = placeholder_service.get_placeholder(
                        pk, is_home=True
                    )
                else:
                    self._home_team_display = _row_team(home_row)
            else:
                self.home_team_name = placeholder_service.get_placeholder(
                    pk, is_home=True
                )

            if not away_rows.empty:
                away_row = away_rows.iloc[0]
                self.away_team_id = away_row["team"]
                self.away_team_name = away_row["team__description"]
                self.away_team_club = _text_or_empty(
                    away_row["team__club__display_name"]
                ) or _text_or_empty(away_row["team__club__name"])
                self.away_team_category = _category_label(away_row["team__category"])
                if pd.isna(self.away_team_name) or self.away_team_name is None:
                    self.away_team_name = placeholder_service.get_placeholder(
                        pk, is_home=False
                    )
                else:
                    self._away_team_display = _row_team(away_row)
            else:
                self.away_team_name = placeholder_service.get_placeholder(
                    pk, is_home=False
                )

        self._score_column_mapping = {
            # "created_time": "Zeit",
            self.home_team_name: self.home_team_name,
            "input": gettext("Spielstand"),
            self.away_team_name: self.away_team_name,
        }

        self._split_score_column_mapping = {
            "team__description": gettext("Team"),
            1: gettext("1. Halbzeit"),
            2: gettext("2. Halbzeit"),
            "final": gettext("Endstand"),
        }

        self.score_output_columns = self._score_column_mapping.values()
        self.split_score_output_columns = self._split_score_column_mapping.values()

    def _apply_historical_names(self):
        """Show each team under the name valid on this game's gameday."""
        team_ids = set()
        for frame in (self.gameresult, self.events):
            if not frame.empty and "team" in frame.columns:
                team_ids.update(int(value) for value in frame["team"].dropna().tolist())
        if self.game.officials_id:  # pragma: no branch -- officials is non-nullable
            team_ids.add(int(self.game.officials_id))
        histories = history_by_team_ids(sorted(team_ids))
        on_date = self.game.gameday.date
        for frame in (self.gameresult, self.events):
            if frame.empty or "team" not in frame.columns:
                continue
            for index, row in frame.iterrows():
                if pd.isna(row["team"]):
                    continue
                frame.at[index, "team__description"] = team_name_as_of_rows(
                    _text_or_empty(row["team__description"]),
                    histories.get(int(row["team"]), []),
                    on_date,
                )

    @property
    def fan_display(self):
        """Resolved fan display for the public game page, per side."""
        teams = [
            team
            for team in (self._home_team_display, self._away_team_display)
            if team is not None
        ]
        displays = resolve_fan_displays(teams) if teams else {}
        home_name, home_badge = _fan_side(
            self._home_team_display,
            displays.get(
                getattr(self._home_team_display, "pk", None),
                None,
            ),
        )
        away_name, away_badge = _fan_side(
            self._away_team_display,
            displays.get(
                getattr(self._away_team_display, "pk", None),
                None,
            ),
        )
        if self._home_team_display is None:
            home_name = self.home_team_name
        if self._away_team_display is None:
            away_name = self.away_team_name
        return {
            "home_club": home_name,
            "home_category": home_badge,
            "away_club": away_name,
            "away_category": away_badge,
        }

    def _prepare_team_logs(self):
        events = self.events

        misc_events = [CLOCK, GAME_START, SECOND_HALF_START, OVERTIME, GAME_END]

        # events.input = events.apply(lambda x: )
        events.team = events.apply(
            lambda x: None if x.event in misc_events else x.event, axis=1
        )
        events.event = events.apply(self._format_event, axis=1)

        events.player = events.player.apply(
            lambda x: "" if pd.isna(x) else f"#{str(int(x))}"
        )
        # events.input = events.input.apply(lambda x: '' if pd.isna(x) else f": {x}")
        events["is_scoring_play"] = events.value > 0
        events["event_with_player"] = events.apply(
            self._format_event_with_player, axis=1
        )
        return events

    @staticmethod
    def _format_event_with_player(row: pd.Series) -> str:
        if row.event in [PAT1, PAT2] and row.value == 0:
            # A missed try keeps its strike-through and tells why it failed
            # (`nicht verwandelt · Tackle #2`), like the liveticker does.
            parts = [f"<s>{event_label(row.event)}</s>"]
            for key in ("player", "input"):
                value = row.get(key)
                if value is not None and not pd.isna(value) and str(value).strip():
                    parts.append(str(value).strip())
            return " ".join(parts)

        row_input = "" if pd.isna(row.input) else row.input

        if row.event == TIMEOUT:
            return f"{event_label(row.event).strip()} @ {GamedayGameService._format_time_string(row.input)}"

        return f"{event_label(row.event)} {row.player} {row_input}"

    @staticmethod
    def _format_event(row: pd.Series) -> str:
        if row.event == CLOCK:
            return f"{event_label(row.event)}: {GamedayGameService._format_time_string(row.input)}"

        if row.event in [GAME_START, SECOND_HALF_START, OVERTIME, GAME_END]:
            return f"<b>{event_label(row.event)}</b>"

        return row.event

    @staticmethod
    def _format_time_string(time_string: str) -> str:
        if ":" not in time_string:
            return time_string

        parts = time_string.split(":")
        return ":".join([parts[0], f"{parts[-1]:0>2}"])

    def get_split_score_table(self) -> (pd.DataFrame, bool):
        if not self.events_ready:
            return EmptySplitScoreTable, True

        events = self.events.copy()
        split_score_repaired = False

        ct = pd.crosstab(
            events.team__description, events.half, events.value, aggfunc="sum"
        )
        ct["final"] = ct.sum(axis=1)
        ct = ct.rename_axis(None, axis=1).reset_index()

        if len(ct.columns) != 4:
            ct = self._repair_broken_split_score(ct)
            split_score_repaired = True

        return (
            ct.rename(columns=self._split_score_column_mapping)[
                self.split_score_output_columns
            ],
            split_score_repaired,
        )

    def get_staff_game_end_notes(self):
        return (
            GameSetup.objects.filter(gameinfo=self.game.pk)
            .values(
                *[
                    "gameinfo__officials__name",
                    "homeCaptain",
                    "awayCaptain",
                    "note",
                ]
            )
            .first()
        )

    def _repair_broken_split_score(self, split_score_ct: pd.DataFrame) -> pd.DataFrame:
        split_score_columns = set(split_score_ct.columns)
        missing_columns = (
            set(self._split_score_column_mapping.keys()) - split_score_columns
        )

        for col_name in missing_columns:
            split_score_ct[col_name] = 0

        return split_score_ct

    def _validate_events_data(self, team_events) -> tuple[bool, list]:
        """
        Validate that event data contains expected teams.

        Returns:
            (is_valid, teams_in_events) - tuple of (bool, list of team names)
        """
        if team_events.empty:
            return False, []

        teams_in_events = [
            t
            for t in team_events["team__description"].unique().tolist()
            if t is not None and pd.notna(t)
        ]
        expected_teams = {self.home_team_name, self.away_team_name}
        actual_teams = set(teams_in_events)

        # Check if actual teams don't match expected
        if actual_teams != expected_teams:
            logger.warning(
                f"Events data mismatch for game {self.game.pk}: "
                f"Expected {expected_teams}, got {actual_teams}"
            )
            return False, teams_in_events

        return True, teams_in_events

    def get_events_table(self):
        if not self.events_ready:
            return EmptyEventsTable
        events = self.events.copy()

        static_events = events[pd.isna(events.team)].copy()
        team_events = events[~pd.isna(events.team)].copy()

        # NEW: Validate data before processing
        is_valid, teams_in_events = self._validate_events_data(team_events)
        if not is_valid:
            logger.error(
                f"Cannot generate events table for game {self.game.pk} - "
                f"event teams {teams_in_events} don't match expected "
                f"{self.home_team_name} vs {self.away_team_name}. "
                f"Game ID: {self.game.pk}, Gameday ID: {self.game.gameday.pk}"
            )
            return EventsTableError(
                home_team=self.home_team_name,
                away_team=self.away_team_name,
                events_teams=teams_in_events,
                game_id=self.game.pk,
            )

        event_ct = pd.crosstab(
            index=team_events.id,
            columns=team_events.team__description,
            values=team_events.event_with_player,
            aggfunc="first",
        ).fillna("")

        event_ct = event_ct.merge(
            right=team_events[["id", "created_time", "player"]],
            left_index=True,
            right_on="id",
        )

        scores_ct = pd.crosstab(
            team_events.id,
            team_events.team__description,
            values=team_events.value,
            aggfunc="sum",
        )
        scores_ct = scores_ct.fillna(0).astype(int).cumsum().ffill()
        scores_ct["score"] = scores_ct.apply(
            lambda x: f"{x[self.home_team_name]}:{x[self.away_team_name]}", axis=1
        )
        scores_ct["previous_score"] = scores_ct.score != scores_ct.score.shift(1)
        scores_ct.score = scores_ct.apply(
            lambda x: x.score if x.previous_score else "", axis=1
        )

        event_ct = event_ct.merge(
            right=scores_ct[["score"]],
            left_on="id",
            right_index=True,
            suffixes=("", ""),
        )

        event_ct = (
            pd.concat(
                objs=[
                    event_ct,
                    static_events[["id", "created_time", "event"]].rename(
                        columns={"event": "input"}
                    ),
                ]
            )
            .fillna("")
            .sort_values("id")
        )

        event_ct.input = event_ct.apply(
            lambda x: x.input if len(x.input) > 0 else x.score, axis=1
        )
        event_ct.created_time = event_ct.created_time.apply(
            lambda x: x.strftime("%H:%M")
        )

        return event_ct.rename(columns=self._score_column_mapping)[
            self.score_output_columns
        ]

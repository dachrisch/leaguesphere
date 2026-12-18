import pandas as pd
from django.utils.translation import gettext as _
from django.utils.translation import gettext_noop

from gamedays.models import Gameinfo
from matchreport.service.model_wrapper import (
    MachtreportModelWrapper,
    PLAYER_PASSCHECK_COLUMN_MAPPING,
)

# The DataFrame keeps the German labels above as stable internal column names;
# only the CSV the staff downloads renames them, so a language switch cannot
# change any sorting or lookup inside the wrapper.
PASSCHECK_CSV_HEADER_KEYS = {
    "gameday_jersey": gettext_noop("matchreport.passcheck_csv.jersey"),
    "playerlist__team__description": gettext_noop("matchreport.passcheck_csv.team"),
    "playerlist__player__pass_number": gettext_noop(
        "matchreport.passcheck_csv.pass_number"
    ),
    "playerlist__player__person__first_name": gettext_noop(
        "matchreport.passcheck_csv.first_name"
    ),
    "playerlist__player__person__last_name": gettext_noop(
        "matchreport.passcheck_csv.last_name"
    ),
    "playerlist__player__person__year_of_birth": gettext_noop(
        "matchreport.passcheck_csv.year_of_birth"
    ),
    "playerlist__player__person__sex": gettext_noop("matchreport.passcheck_csv.sex"),
}


def translated_passcheck_headers() -> list[str]:
    """The passcheck CSV header row in the active language, in column order."""
    return [
        _(PASSCHECK_CSV_HEADER_KEYS[key]) for key in PLAYER_PASSCHECK_COLUMN_MAPPING
    ]


class EmptyMatchReportService:
    def get_passcheck_player_list(self):
        return pd.DataFrame([], columns=PLAYER_PASSCHECK_COLUMN_MAPPING.values())


class MatchreportService:
    @classmethod
    def create(cls, gameday_pk):
        try:
            return cls(gameday_pk)
        except Gameinfo.DoesNotExist:
            return EmptyMatchReportService()

    def __init__(self, pk):
        self.mmw = MachtreportModelWrapper(pk)
        self.gameday_pk = pk

    def get_passcheck_player_list(self):
        return self.mmw.get_gameday_passcheck_player_list()

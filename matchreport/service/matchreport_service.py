import pandas as pd

from gamedays.models import Gameinfo
from matchreport.service.model_wrapper import (
    MachtreportModelWrapper,
    PLAYER_PASSCHECK_COLUMN_MAPPING,
)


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

from django.urls import path

import core.years  # noqa: F401 - registers <year:...>

from .constants import (
    MATCHREPORT_GAMEDAY_LIST,
    MATCHREPORT_GAMEDAY_LIST_AND_YEAR,
    MATCHREPORT_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE,
    MATCHREPORT_GAMEDAY_DETAIL,
    MATCHREPORT_GAME_DETAIL,
    MATCHREPORT_GAMEDAY_PRINT,
    MATCHREPORT_GAME_PRINT,
    MATCHREPORT_GAMEDAY_PASSCHECK_DOWNLOAD,
    MATCHREPORT_GAMEDAY_LIST_CSV_DOWNLOAD,
    MATCHREPORT_GAMEDAY_LIST_CSV_DOWNLOAD_AND_LEAGUE,
)
from matchreport.views import (
    MatchreportGamedayListView,
    MatchreportGamedayDetailView,
    MatchreportGameDetailView,
    MatchreportGamedayPrintView,
    MatchreportGamePrintView,
    MatchreportGamedayPasscheckDownloadView,
    MatchreportGamedayListCsvDownloadView,
)

urlpatterns = [
    path("", MatchreportGamedayListView.as_view(), name=MATCHREPORT_GAMEDAY_LIST),
    path(
        "<year:season>/",
        MatchreportGamedayListView.as_view(),
        name=MATCHREPORT_GAMEDAY_LIST_AND_YEAR,
    ),
    path(
        "<year:season>/<str:league>/",
        MatchreportGamedayListView.as_view(),
        name=MATCHREPORT_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE,
    ),
    path(
        "download/<year:season>/",
        MatchreportGamedayListCsvDownloadView.as_view(),
        name=MATCHREPORT_GAMEDAY_LIST_CSV_DOWNLOAD,
    ),
    path(
        "download/<year:season>/<str:league>/",
        MatchreportGamedayListCsvDownloadView.as_view(),
        name=MATCHREPORT_GAMEDAY_LIST_CSV_DOWNLOAD_AND_LEAGUE,
    ),
    path(
        "gameday/<int:pk>/",
        MatchreportGamedayDetailView.as_view(),
        name=MATCHREPORT_GAMEDAY_DETAIL,
    ),
    path(
        "gameday/<int:pk>/game/<int:game_pk>/",
        MatchreportGameDetailView.as_view(),
        name=MATCHREPORT_GAME_DETAIL,
    ),
    path(
        "gameday/<int:pk>/print/",
        MatchreportGamedayPrintView.as_view(),
        name=MATCHREPORT_GAMEDAY_PRINT,
    ),
    path(
        "gameday/<int:pk>/game/<int:game_pk>/print/",
        MatchreportGamePrintView.as_view(),
        name=MATCHREPORT_GAME_PRINT,
    ),
    path(
        "gameday/<int:pk>/passcheck/download/",
        MatchreportGamedayPasscheckDownloadView.as_view(),
        name=MATCHREPORT_GAMEDAY_PASSCHECK_DOWNLOAD,
    ),
]

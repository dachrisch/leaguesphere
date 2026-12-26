"""``/roster/…`` -- the roster management surface.

These are the canonical management routes from Phase R2 on; the old
``/passcheck/team|player/…`` paths redirect here (see ``passcheck/urls.py``) so
bookmarks keep working. Passcheck's React app and verification API stay under
``/passcheck/`` and ``/api/passcheck/``.
"""

from django.urls import path
from django.views.generic import TemplateView

from roster.constants import (
    ROSTER_APP,
    ROSTER_BAN_CREATE,
    ROSTER_BAN_LIFT,
    ROSTER_BAN_OVERRIDE,
    ROSTER_CARRYOVER,
    ROSTER_IMPORT,
    ROSTER_LIST,
    ROSTER_LIST_FOR_ALL_TEAMS,
    ROSTER_LIST_FOR_SEASON,
    ROSTER_LIST_FOR_YEAR,
    ROSTER_TEAM_GAMEDAYS,
    ROSTER_TEAM_GAMEDAYS_FOR_SEASON,
    ROSTER_PASS_NUMBER,
    ROSTER_PASS_NUMBER_DECIDE,
    ROSTER_PASS_NUMBER_LIST,
    ROSTER_PASS_NUMBER_STATUS,
    ROSTER_PLAYER_CREATE,
    ROSTER_PLAYER_DELETE,
    ROSTER_PLAYER_DETAIL,
    ROSTER_PLAYER_DETAIL_SEASON,
    ROSTER_PLAYER_GAMES_LIST,
    ROSTER_PLAYER_HISTORY,
    ROSTER_PLAYER_LEAVE,
    ROSTER_PLAYER_REACTIVATE,
    ROSTER_PLAYER_TRANSFER,
    ROSTER_PLAYER_UPDATE,
    ROSTER_TEAM_NOT_EXISTENT,
    ROSTER_TRANSFER_LIST,
    ROSTER_TRANSFER_STATUS,
)
from roster.ban_views import (
    PlayerBanCreateView,
    PlayerBanLiftView,
    PlayerBanOverrideView,
)
from roster.import_views import RosterImportView
from roster.player_views import (
    PlayerDetailRedirectView,
    PlayerDetailView,
    RosterPlayerGamesRedirect,
)
from roster.transfer_views import TransferListView
from roster.pass_number_views import (
    PassNumberDecideView,
    PassNumberInboxView,
    PassNumberView,
)
from roster.team_gamedays import TeamGamedaysView
from roster.views import (
    AllTeamListView,
    PlayerlistCreateView,
    PlayerlistDeleteView,
    PlayerlistHistoryView,
    PlayerlistLeaveView,
    PlayerlistReactivateView,
    PlayerlistTransferView,
    PlayerlistUpdateView,
    RosterSeasonView,
    RosterTeamNotExistentView,
    RosterView,
    RosterYearRedirectView,
    SeasonCarryoverView,
)

urlpatterns = [
    path("", TemplateView.as_view(template_name="roster/index.html"), name=ROSTER_APP),
    path(
        "team/all/list/",
        AllTeamListView.as_view(),
        name=ROSTER_LIST_FOR_ALL_TEAMS,
        kwargs={"app": "roster"},
    ),
    path(
        "team/not-existent/",
        RosterTeamNotExistentView.as_view(),
        name=ROSTER_TEAM_NOT_EXISTENT,
    ),
    path(
        "player/<int:pk>/games/list/<int:year>/",
        RosterPlayerGamesRedirect.as_view(),
        name=ROSTER_PLAYER_GAMES_LIST,
    ),
    path(
        "player/<int:pk>/games/list/",
        RosterPlayerGamesRedirect.as_view(),
        name=ROSTER_PLAYER_GAMES_LIST,
    ),
    # The player page is keyed on Player (one URL across transfers), the season
    # is a path segment, and the bare URL redirects to the current season.
    path(
        "player/<int:player_id>/season/<slug:season_slug>/",
        PlayerDetailView.as_view(),
        name=ROSTER_PLAYER_DETAIL_SEASON,
    ),
    path(
        "player/<int:player_id>/",
        PlayerDetailRedirectView.as_view(),
        name=ROSTER_PLAYER_DETAIL,
    ),
    path("player/create/", PlayerlistCreateView.as_view(), name=ROSTER_PLAYER_CREATE),
    # A player action scoped to the season the row was shown in. The season is a
    # path segment (`.../season/5/`) because it is part of the address a person
    # copies; the bare route stays for a row without a season.
    path(
        "player/<int:pk>/update/season/<int:season_id>/",
        PlayerlistUpdateView.as_view(),
        name=ROSTER_PLAYER_UPDATE,
    ),
    path(
        "player/<int:pk>/update/",
        PlayerlistUpdateView.as_view(),
        name=ROSTER_PLAYER_UPDATE,
    ),
    path(
        "player/<int:pk>/delete/season/<int:season_id>/",
        PlayerlistDeleteView.as_view(),
        name=ROSTER_PLAYER_DELETE,
    ),
    path(
        "player/<int:pk>/delete/",
        PlayerlistDeleteView.as_view(),
        name=ROSTER_PLAYER_DELETE,
    ),
    path(
        "player/<int:pk>/leave/season/<int:season_id>/",
        PlayerlistLeaveView.as_view(),
        name=ROSTER_PLAYER_LEAVE,
    ),
    path(
        "player/<int:pk>/leave/",
        PlayerlistLeaveView.as_view(),
        name=ROSTER_PLAYER_LEAVE,
    ),
    path(
        "player/<int:pk>/reactivate/season/<int:season_id>/",
        PlayerlistReactivateView.as_view(),
        name=ROSTER_PLAYER_REACTIVATE,
    ),
    path(
        "player/<int:pk>/reactivate/",
        PlayerlistReactivateView.as_view(),
        name=ROSTER_PLAYER_REACTIVATE,
    ),
    path(
        "player/<int:pk>/history/season/<int:season_id>/",
        PlayerlistHistoryView.as_view(),
        name=ROSTER_PLAYER_HISTORY,
    ),
    path(
        "player/<int:pk>/history/",
        PlayerlistHistoryView.as_view(),
        name=ROSTER_PLAYER_HISTORY,
    ),
    path(
        "player/<int:pk>/transfer/season/<int:season_id>/",
        PlayerlistTransferView.as_view(),
        name=ROSTER_PLAYER_TRANSFER,
    ),
    path(
        "player/<int:pk>/transfer/",
        PlayerlistTransferView.as_view(),
        name=ROSTER_PLAYER_TRANSFER,
    ),
    path("transfer/list/", TransferListView.as_view(), name=ROSTER_TRANSFER_LIST),
    path(
        "transfer/list/status/<str:status>/",
        TransferListView.as_view(),
        name=ROSTER_TRANSFER_STATUS,
    ),
    path(
        "player/<int:pk>/ban/season/<int:season_id>/",
        PlayerBanCreateView.as_view(),
        name=ROSTER_BAN_CREATE,
    ),
    path(
        "player/<int:pk>/ban/",
        PlayerBanCreateView.as_view(),
        name=ROSTER_BAN_CREATE,
    ),
    path(
        "player/<int:pk>/pass-number/season/<int:season_id>/",
        PassNumberView.as_view(),
        name=ROSTER_PASS_NUMBER,
    ),
    path(
        "player/<int:pk>/pass-number/",
        PassNumberView.as_view(),
        name=ROSTER_PASS_NUMBER,
    ),
    path(
        "player-change-request/list/",
        PassNumberInboxView.as_view(),
        name=ROSTER_PASS_NUMBER_LIST,
    ),
    path(
        "player-change-request/list/status/<str:status>/",
        PassNumberInboxView.as_view(),
        name=ROSTER_PASS_NUMBER_STATUS,
    ),
    path(
        "player-change-request/<int:pk>/decide/",
        PassNumberDecideView.as_view(),
        name=ROSTER_PASS_NUMBER_DECIDE,
    ),
    path(
        "ban/<int:pk>/override/",
        PlayerBanOverrideView.as_view(),
        name=ROSTER_BAN_OVERRIDE,
    ),
    path("ban/<int:pk>/lift/", PlayerBanLiftView.as_view(), name=ROSTER_BAN_LIFT),
    path("team/<int:pk>/list/", RosterView.as_view(), name=ROSTER_LIST),
    path(
        "team/<int:pk>/gamedays/",
        TeamGamedaysView.as_view(),
        name=ROSTER_TEAM_GAMEDAYS,
    ),
    path(
        "team/<int:pk>/gamedays/season/<int:season_id>/",
        TeamGamedaysView.as_view(),
        name=ROSTER_TEAM_GAMEDAYS_FOR_SEASON,
    ),
    path(
        "team/<int:pk>/list/season/<int:season_id>/",
        RosterSeasonView.as_view(),
        name=ROSTER_LIST_FOR_SEASON,
    ),
    path(
        "team/<int:pk>/season/<int:season_id>/carryover/",
        SeasonCarryoverView.as_view(),
        name=ROSTER_CARRYOVER,
    ),
    path(
        "team/<int:pk>/season/<int:season_id>/import/",
        RosterImportView.as_view(),
        name=ROSTER_IMPORT,
    ),
    path(
        "team/<int:pk>/list/<int:season>/",
        RosterYearRedirectView.as_view(),
        name=ROSTER_LIST_FOR_YEAR,
    ),
]

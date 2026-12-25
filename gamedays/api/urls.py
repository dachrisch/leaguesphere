from django.urls import path, include
from rest_framework.routers import DefaultRouter

from gamedays.api.game_views import (
    GameLogAPIView,
    GameSummaryAPIView,
    GameHalftimeAPIView,
    GameFinalizeUpdateView,
    GameSetupCreateOrUpdateView,
    GameDeviceLockAPIView,
    GamesToWhistleAPIView,
    GameRosterAPIView,
    ConfigPenalties,
    ConfigRules,
    GamePossessionAPIView,
    GameScoreAPIView,
)
from gamedays.api.deploy_gate import DeployGateAPIView
from gamedays.api.snapshot import SnapshotAPIView
from gamedays.api.venue_map import VenueMapAPIView
from gamedays.api.views import (
    AutoAssignOfficialsView,
    GamedayListAPIView,
    GameinfoUpdateAPIView,
    GamedayRetrieveUpdate,
    GamedayScheduleView,
    GameOfficialCreateOrUpdateView,
    GamedayPublishAPIView,
    GameResultUpdateAPIView,
    GamedayViewSet,
    SeasonViewSet,
    LeagueViewSet,
    TeamViewSet,
    GameResultsListView,
    GameResultsUpdateView,
)
from gamedays.constants import (
    API_GAMEDAY_WHISTLEGAMES,
    API_GAMEDAY_LIST,
    API_GAMELOG,
    API_CONFIG_SCORECARD_PENALTIES,
    API_CONFIG_SCORECARD_RULES,
    API_GAME_POSSESSION,
    API_GAME_SCORE,
    API_GAME_FINALIZE,
    API_GAME_HALFTIME,
    API_GAME_OFFICIALS,
    API_GAME_SETUP,
    API_GAME_DEVICE,
)

router = DefaultRouter()
# ``/x.json`` would hand every action an unexpected ``format`` argument (500)
router.include_format_suffixes = False
router.register(r"gamedays", GamedayViewSet, basename="gameday")
router.register(r"seasons", SeasonViewSet, basename="season")
router.register(r"leagues", LeagueViewSet, basename="league")
router.register(r"teams", TeamViewSet, basename="team")

urlpatterns = [
    path("", include(router.urls)),
    path(
        "gamedays/",
        include(
            [
                path(
                    "gameinfo/<int:pk>/result/",
                    GameResultUpdateAPIView.as_view(),
                    name="api-gamedays-game-result",
                ),
                path(
                    "game/<int:pk>/setup",
                    GameSetupCreateOrUpdateView.as_view(),
                    name="api-gamedays-game-setup",
                ),
                path(
                    "<int:pk>/publish/",
                    GamedayPublishAPIView.as_view(),
                    name="api-gamedays-publish",
                ),
                path(
                    "<int:pk>/details",
                    GamedayScheduleView.as_view(),
                    name="api-gamedays-schedule",
                ),
                path(
                    "<int:gameday_pk>/games/",
                    GameResultsListView.as_view(),
                    name="api-gameday-games",
                ),
                path(
                    "<int:gameday_pk>/games/<int:game_pk>/results/",
                    GameResultsUpdateView.as_view(),
                    name="api-gameday-game-results",
                ),
            ]
        ),
    ),
    path("gameday/list/", GamedayListAPIView.as_view(), name=API_GAMEDAY_LIST),
    path("snapshot/", SnapshotAPIView.as_view(), name="api-snapshot"),
    path("venues/map/", VenueMapAPIView.as_view(), name="api-venue-map"),
    path("deploy-gate/", DeployGateAPIView.as_view(), name="api-deploy-gate"),
    path(
        "gameinfo/<int:pk>/",
        GameinfoUpdateAPIView.as_view(),
        name="api-gameinfo-retrieve-update",
    ),
    path(
        "gameinfo/<int:pk>/result/",
        GameResultUpdateAPIView.as_view(),
        name="api-game-result",
    ),
    path(
        "gameday/<int:pk>/",
        GamedayRetrieveUpdate.as_view(),
        name="api-gameday-retrieve-update",
    ),
    path(
        "gameday/<int:pk>/publish/",
        GamedayPublishAPIView.as_view(),
        name="api-gameday-publish",
    ),
    path(
        "gameday/<int:pk>/details",
        GamedayScheduleView.as_view(),
        name="api-gameday-schedule",
    ),
    path(
        "gameday/<int:pk>/officials/<str:team>",
        GamesToWhistleAPIView.as_view(),
        name=API_GAMEDAY_WHISTLEGAMES,
    ),
    path("gamelog/<int:id>", GameLogAPIView.as_view(), name=API_GAMELOG),
    path(
        "game/<int:pk>/setup",
        GameSetupCreateOrUpdateView.as_view(),
        name=API_GAME_SETUP,
    ),
    path(
        "game/<int:pk>/device",
        GameDeviceLockAPIView.as_view(),
        name=API_GAME_DEVICE,
    ),
    path(
        "game/<int:pk>/summary",
        GameSummaryAPIView.as_view(),
        name="api-game-summary",
    ),
    path(
        "game/<int:pk>/roster",
        GameRosterAPIView.as_view(),
        name="api-game-roster",
    ),
    path(
        "game/<int:pk>/officials",
        GameOfficialCreateOrUpdateView.as_view(),
        name=API_GAME_OFFICIALS,
    ),
    path(
        "game/<int:pk>/halftime", GameHalftimeAPIView.as_view(), name=API_GAME_HALFTIME
    ),
    path(
        "game/<int:pk>/finalize",
        GameFinalizeUpdateView.as_view(),
        name=API_GAME_FINALIZE,
    ),
    path(
        "game/<int:pk>/possession",
        GamePossessionAPIView.as_view(),
        name=API_GAME_POSSESSION,
    ),
    path(
        "game/<int:pk>/score",
        GameScoreAPIView.as_view(),
        name=API_GAME_SCORE,
    ),
    path(
        "gameday/<int:pk>/auto-assign-officials/",
        AutoAssignOfficialsView.as_view(),
        name="api-gameday-auto-assign-officials",
    ),
    path(
        "config/scorecard/penalties",
        ConfigPenalties.as_view(),
        name=API_CONFIG_SCORECARD_PENALTIES,
    ),
    path(
        "config/scorecard/rules",
        ConfigRules.as_view(),
        name=API_CONFIG_SCORECARD_RULES,
    ),
]

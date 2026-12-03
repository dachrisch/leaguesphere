"""API views for the gamedays app.

This module is the import surface for ``gamedays/api/urls.py`` and the tests;
the views themselves live in ``gameday_views.py`` (gameday ViewSet, list,
publish, schedule, seasons/leagues/teams) and ``result_views.py`` (game and
result edits). The bodies behind the result update and the publish /
designer-state / migration-plan actions live in
``gamedays/service/result_update_service.py`` and
``gamedays/service/gameday_publish_service.py``.
"""

# Patch seams kept on this module: tests and other apps patch
# ``gamedays.api.views.record_result_correction`` (the event-log write) and
# ``gamedays.api.views.designer_hooks`` (canvas publish/progression). Both are
# resolved through this module at call time.
from gameevents.service.result import (  # noqa: F401
    NegativeResult,
    record_result_correction,
)
from gamedays.service import designer_hooks  # noqa: F401

from .gameday_views import (
    AutoAssignOfficialsView,
    GamedayCreateView,
    GamedayListAPIView,
    GamedayPublishAPIView,
    GamedayRetrieveUpdate,
    GamedayScheduleView,
    GamedayViewSet,
    GameResultsListView,
    LeagueViewSet,
    SeasonViewSet,
    StandardResultsSetPagination,
    TeamViewSet,
    _check_gameday_mutation_permission,
    generate_gameday_games_etag,
    generate_gameday_list_etag,
)
from .result_views import (
    GameinfoUpdateAPIView,
    GameOfficialCreateOrUpdateView,
    GameResultsUpdateView,
    GameResultUpdateAPIView,
)

__all__ = [
    "AutoAssignOfficialsView",
    "GameinfoUpdateAPIView",
    "GamedayCreateView",
    "GamedayListAPIView",
    "GamedayPublishAPIView",
    "GamedayRetrieveUpdate",
    "GamedayScheduleView",
    "GamedayViewSet",
    "GameOfficialCreateOrUpdateView",
    "GameResultsListView",
    "GameResultsUpdateView",
    "GameResultUpdateAPIView",
    "LeagueViewSet",
    "NegativeResult",
    "SeasonViewSet",
    "StandardResultsSetPagination",
    "TeamViewSet",
    "_check_gameday_mutation_permission",
    "designer_hooks",
    "generate_gameday_games_etag",
    "generate_gameday_list_etag",
    "record_result_correction",
]

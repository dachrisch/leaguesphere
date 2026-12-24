from django.conf import settings
from django.urls import path

from core.url_service import UrlService
from liveticker.constants import (
    LIVETICKER_CALENDAR_GAMEDAY,
    LIVETICKER_CALENDAR_LEAGUE,
    LIVETICKER_CALENDAR_TEAM,
    LIVETICKER_HOME,
    LIVETICKER_STATUS,
    LIVETICKER_SWISS_STANDINGS,
    LIVETICKER_V1_HOME,
    LIVETICKER_V2_GAMEDAY,
    LIVETICKER_V2_GAME,
    LIVETICKER_V2_HOME,
    LIVETICKER_V2_RESULT_CARD,
    LIVETICKER_V2_SW,
)
from liveticker.views import (
    LivetickerHomeView,
    LivetickerV2ServiceWorkerView,
    LivetickerV2View,
    LivetickerView,
    SwissStandingsPublicView,
    calendar_feed,
    liveticker_status,
    result_card,
)


def gameday_ticker_url(gameday):
    """Public ticker URL for one gameday, in the form the active app reads.

    The v2 app uses paths (no query parameters); the legacy app still needs
    its ``league``/``gameday`` query, so the flag picks the shape.
    """
    if getattr(settings, "LIVETICKER_V2_ENABLED", False):
        return UrlService.build_absolute_url(
            LIVETICKER_V2_GAMEDAY, {"gameday_id": gameday.pk}
        )
    return (
        f"{UrlService.build_absolute_url(LIVETICKER_HOME)}"
        f"?league={gameday.league.slug}&gameday={gameday.pk}"
    )


def league_calendar_url(league_id):
    """The league's public calendar feed (ICS)."""
    return UrlService.build_absolute_url(
        LIVETICKER_CALENDAR_LEAGUE, {"league_id": league_id}
    )


urlpatterns = [
    # The public front door: redirects to v2 while LIVETICKER_V2_ENABLED is on.
    path("", LivetickerHomeView.as_view(), name=LIVETICKER_HOME),
    # Sunset: the legacy app stays reachable here until it is removed
    # (docs/topics/features/legacy-app-sunset.md).
    path("v1/", LivetickerView.as_view(), name=LIVETICKER_V1_HOME),
    path("status/", liveticker_status, name=LIVETICKER_STATUS),
    path("v2/", LivetickerV2View.as_view(), name=LIVETICKER_V2_HOME),
    path(
        "v2/sw.js",
        LivetickerV2ServiceWorkerView.as_view(),
        name=LIVETICKER_V2_SW,
    ),
    # A share image, not a page: the worker already passes this prefix
    # through uncached (F1), and the view revalidates with ETag/Last-Modified.
    path(
        "v2/result-card/<int:game_id>.png",
        result_card,
        name=LIVETICKER_V2_RESULT_CARD,
    ),
    path(
        "v2/gameday/<int:gameday_id>/",
        LivetickerV2View.as_view(),
        name=LIVETICKER_V2_GAMEDAY,
    ),
    path(
        "v2/gameday/<int:gameday_id>/game/<int:game_id>/",
        LivetickerV2View.as_view(),
        name=LIVETICKER_V2_GAME,
    ),
    path(
        "swiss/<int:gameday_id>/standings/",
        SwissStandingsPublicView.as_view(),
        name=LIVETICKER_SWISS_STANDINGS,
    ),
    # Calendar subscriptions live outside /liveticker/v2/ on purpose: the
    # service worker's scope must not cover a feed a phone polls in the
    # background.
    path(
        "calendar/team/<int:team_id>.ics",
        calendar_feed,
        {"kind": "team"},
        name=LIVETICKER_CALENDAR_TEAM,
    ),
    path(
        "calendar/league/<int:league_id>.ics",
        calendar_feed,
        {"kind": "league"},
        name=LIVETICKER_CALENDAR_LEAGUE,
    ),
    path(
        "calendar/gameday/<int:gameday_id>.ics",
        calendar_feed,
        {"kind": "gameday"},
        name=LIVETICKER_CALENDAR_GAMEDAY,
    ),
]

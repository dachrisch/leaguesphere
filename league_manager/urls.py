"""league_manager URL Configuration

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/3.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.auth import views as auth_view
from django.contrib.sitemaps.views import sitemap
from django.core.cache import cache
from django.http import JsonResponse
from django.urls import path, include
from django.views import View
from django.views.generic import TemplateView, RedirectView
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.permissions import IsAdminUser

from gamedays.constants import LEAGUE_GAMEDAY_LIST
from gamedays.urls import flagfun_urlpatterns
from league_manager.constants import (
    LEAGUE_MANAGER_MAINTENANCE,
    MAINTENANCE_CONFIG_CACHE_KEY,
    static_info_url_pattern,
)
from league_manager.models import SiteConfiguration


class HealthCheckView(View):
    """
    Simple synchronous health check endpoint.

    Replaced async health_check.views.HealthCheckView which caused
    gunicorn worker deadlocks when running under sync WSGI with
    async-to-sync bridge (asgiref). The complex health checks
    would hang indefinitely, triggering worker timeouts and
    cascading failures.
    """

    def get(self, request):
        config = cache.get(MAINTENANCE_CONFIG_CACHE_KEY)
        if config is None:
            db_config = SiteConfiguration.objects.first()
            if db_config and hasattr(db_config, "maintenance_scope"):
                scope = db_config.maintenance_scope
            else:
                scope = "off"
        else:
            scope = config.get("scope", "off")
        maintenance_active = scope not in ("off", None)
        return JsonResponse(
            {"status": "healthy", "maintenance_mode": maintenance_active}
        )


class HealthVersionView(View):
    """Report the commit SHA baked into this image.

    The Phase 0c equivalence harness compares `/health/version/` on the ref
    and cand deployments before trusting a report: a cand that silently kept
    the old image would otherwise look "equivalent".
    """

    def get(self, request):
        return JsonResponse({"sha": getattr(settings, "BUILD_SHA", "unknown")})


from league_manager.views import (
    facts_json_view,
    public_openapi_view,
    agent_card_json_view,
    database_error_view,
    set_language,
    DemoInfoView,
    HelpIndexView,
    HelpTopicView,
)
from access.league_admin import league_admin_site
from access.views.impersonation import ImpersonationAwareLogoutView
from access.views.requests import InboxView
from journey.progress_view import GameProgressPageView
from league_manager.navigation_api import NavCatalogueView, NavSearchView
from gamedays.venue_map import venue_map_page
from liveticker.stream.views import liveticker_stream_health
from gamedays.service.team_urls import (
    TEAM_DASHBOARD_SEASON_URL,
    TEAM_DASHBOARD_URL,
)
from teammanager.club_detail import clubdetail
from teammanager.association_detail import association_detail
from teammanager.association_edit import AssociationEditView
from teammanager.association_history import AssociationHistoryView
from officials.course_signup_views import OfficialAssociationCsvView
from officials.views import OfficialAssociationListView
from teammanager.association_index import association_index
from teammanager.club_history import ClubHistoryView
from teammanager.club_index import club_index
from teammanager.team_dashboard import team_dashboard
from teammanager.club_lists import club_season_games, club_venue_gamedays
from teammanager.club_referees import ClubRefereeReassignView
from teammanager.team_edit import TeamEditView
from teammanager.views import ClubEditView, ClubVenueGeocodeView
from league_manager.sitemaps import (
    StaticViewSitemap,
    LeaguetableSitemap,
    GamedaySitemap,
    PasscheckTeamSitemap,
    OfficialsSitemap,
)

# Sitemap configuration
sitemaps = {
    "static": StaticViewSitemap,
    "leaguetable": LeaguetableSitemap,
    "gamedays": GamedaySitemap,
    "passcheck": PasscheckTeamSitemap,
    "officials": OfficialsSitemap,
}

urlpatterns = [
    path(
        static_info_url_pattern("sitemap"),
        sitemap,
        {"sitemaps": sitemaps},
        name="django.contrib.sitemaps.views.sitemap",
    ),
    # Static agent/crawler info files render straight from templates.
    path(
        static_info_url_pattern("robots"),
        TemplateView.as_view(template_name="robots.txt", content_type="text/plain"),
        name="robots-txt",
    ),
    path(
        static_info_url_pattern("llms"),
        TemplateView.as_view(template_name="llms.txt", content_type="text/plain"),
        name="llms-txt",
    ),
    path(
        static_info_url_pattern("llms-full"),
        TemplateView.as_view(template_name="llms-full.txt", content_type="text/plain"),
        name="llms-full-txt",
    ),
    path(
        static_info_url_pattern("security"),
        TemplateView.as_view(template_name="security.txt", content_type="text/plain"),
        name="security-txt",
    ),
    path(
        static_info_url_pattern("llms-dynamic"),
        TemplateView.as_view(
            template_name="llms-dynamic.txt", content_type="text/plain"
        ),
        name="llms-dynamic-txt",
    ),
    path(
        static_info_url_pattern("facts"),
        facts_json_view,
        name="facts-json",
    ),
    path(
        static_info_url_pattern("data-license"),
        TemplateView.as_view(
            template_name="data-license.txt", content_type="text/plain; charset=utf-8"
        ),
        name="data-license-txt",
    ),
    # Public OpenAPI document: /api/snapshot/ only. The full schema of the
    # internal endpoints stays staff-only at /api/schema/.
    path(
        static_info_url_pattern("openapi"),
        public_openapi_view,
        name="public-openapi",
    ),
    path(
        static_info_url_pattern("agents"),
        TemplateView.as_view(template_name="agents.md", content_type="text/markdown"),
        name="agents-md",
    ),
    # llms.txt linked /agents/ before the markdown file existed
    path("agents/", RedirectView.as_view(pattern_name="agents-md", permanent=True)),
    path(
        static_info_url_pattern("agent-card"),
        agent_card_json_view,
        name="agent-card",
    ),
    path(
        "maintenance/",
        TemplateView.as_view(template_name="league_manager/maintenance.html"),
        name=LEAGUE_MANAGER_MAINTENANCE,
    ),
    path("help/", HelpIndexView.as_view(), name="help-index"),
    path("help/<slug:slug>/", HelpTopicView.as_view(), name="help-topic"),
    path("admin/", admin.site.urls),
    path("i18n/setlang/", set_language, name="set_language"),
    path("database-error/", database_error_view, name="database-error"),
    # OpenAPI schema (Phase 8, C1): staff-only. The schema is committed at
    # schema/openapi.yaml and checked for drift in CI; the route is for
    # humans and tooling on a running instance, never a public contract.
    path(
        "api/schema/",
        SpectacularAPIView.as_view(permission_classes=[IsAdminUser]),
        name="openapi-schema",
    ),
    path(
        "api/schema/swagger-ui/",
        SpectacularSwaggerView.as_view(
            url_name="openapi-schema", permission_classes=[IsAdminUser]
        ),
        name="openapi-swagger-ui",
    ),
    # ToDo: fix gameday urls
    path("api/me/", include("access.api.urls")),
    path("api/nav/search/", NavSearchView.as_view(), name="api-nav-search"),
    path(
        "api/nav/catalogue/",
        NavCatalogueView.as_view(),
        name="api-nav-catalogue",
    ),
    path("requests/", InboxView.as_view(), name="requests-inbox"),
    path("access/", include("access.urls")),
    # R4-3: the league admins' configuration surface (D14, D22), a second
    # admin site. Its instance namespace is "access", so the entry point
    # reverses as `access:league-admin`.
    path(
        "league-admin/",
        include((league_admin_site.get_urls(), "admin"), namespace="access"),
    ),
    path("api/chat/", include("league_manager.chat_agent.urls")),
    path("api/", include("gameevents.api.urls")),
    path("api/", include("gamedays.api.urls")),
    path("api/league-table/", include("league_table.api.urls")),
    path("api/designer/", include("gameday_designer.urls")),
    path("api/game-progress/", include("journey.api.progress_urls")),
    path("api/liveticker/", include("liveticker.api.urls")),
    path("api/officials/", include("officials.api.urls")),
    path("api/passcheck/", include("passcheck.api.urls")),
    path("api/roster/", include("roster.api.urls")),
    path("api/journey/", include("journey.urls")),
    path("share/", include("share.urls")),
    path("home/", include("home.urls")),
    path("notifications/", include("notifications.urls")),
    path(
        "gamedays/progress/", GameProgressPageView.as_view(), name="game-progress-page"
    ),
    path("gamedays/gameday/design/", include("gameday_designer.app_urls")),
    path("journeys/", include("journey.urls")),
    path("officials/", include("officials.urls")),
    path("venues/map/", venue_map_page, name="venue-map-page"),
    path("", include(flagfun_urlpatterns)),
    path("teammanager/", include("teammanager.urls")),
    # The public association and club indexes/profiles sit at the root, not
    # under /teammanager/: they are fan-facing pages, the views live in
    # teammanager.
    path("association/", association_index, name="association-list"),
    path(
        "association/<slug:slug>/edit/",
        AssociationEditView.as_view(),
        name="association-edit",
    ),
    path(
        "association/<slug:slug>/history/",
        AssociationHistoryView.as_view(),
        name="association-history",
    ),
    path(
        "association/<slug:slug>/officials/",
        OfficialAssociationListView.as_view(),
        name="association-officials",
    ),
    path(
        "association/<slug:slug>/officials/csv/",
        OfficialAssociationCsvView.as_view(),
        name="association-officials-csv",
    ),
    path(
        "association/<slug:slug>/",
        association_detail,
        name="association-detail",
    ),
    path("club/", club_index, name="club-list"),
    path("club/<slug:slug>/history/", ClubHistoryView.as_view(), name="club-history"),
    path(
        "club/<slug:slug>/venue-geocode/",
        ClubVenueGeocodeView.as_view(),
        name="club-venue-geocode",
    ),
    path("club/<slug:slug>/edit/", ClubEditView.as_view(), name="club-edit"),
    path(
        "club/<slug:slug>/team/<int:pk>/edit/",
        TeamEditView.as_view(),
        name="team-edit",
    ),
    path(
        "club/<slug:slug>/gamedays/",
        club_venue_gamedays,
        name="club-venue-gamedays",
    ),
    path(
        "club/<slug:slug>/games/",
        club_season_games,
        name="club-season-games",
    ),
    path(
        "club/<slug:slug>/referees/reassign/",
        ClubRefereeReassignView.as_view(),
        name="club-referee-reassign",
    ),
    path(
        "club/<slug:slug>/team/<int:pk>/list/season/<int:season_id>/",
        team_dashboard,
        name=TEAM_DASHBOARD_SEASON_URL,
    ),
    path(
        "club/<slug:slug>/team/<int:pk>/list/",
        team_dashboard,
        name=TEAM_DASHBOARD_URL,
    ),
    path("club/<slug:slug>/", clubdetail, name="club-detail"),
    path("scorecard/v2/", include("scorecard_v2.urls")),
    path("scorecard/", include("scorecard.urls")),
    path("liveticker/", include("liveticker.urls")),
    path("leaguetable/", include("league_table.urls")),
    path("gamedays/", include("gamedays.urls")),
    path("passcheck/", include("passcheck.urls")),
    path("roster/", include("roster.urls")),
    path("matchreport/", include("matchreport.urls")),
    path("dal/", include("league_manager.dal.urls")),
    path("dbaccess/", include("dbaccess.urls")),
    path("demo-info/", DemoInfoView.as_view(), name="demo_info"),
    path(
        "",
        RedirectView.as_view(
            pattern_name=LEAGUE_GAMEDAY_LIST,
            permanent=True,
            query_string=True,
        ),
    ),
    path(
        "login/",
        auth_view.LoginView.as_view(template_name="registration/login.html"),
        name="login",
    ),
    path(
        "logout/",
        ImpersonationAwareLogoutView.as_view(template_name="registration/logout.html"),
        name="logout",
    ),
    # path('api-auth/', include('rest_framework.urls', namespace='rest_framework')),
    # /accounts/login/ never existed in this URLconf, but stale links,
    # bookmarks, cached HTML and bundles from before the designer took its
    # login route from the server still point there. Redirect them to the real
    # login page, keeping ?next=, so an expired session lands on a 200, not a
    # 404 (#3021).
    path(
        "accounts/login/",
        RedirectView.as_view(
            pattern_name="login",
            permanent=False,
            query_string=True,
        ),
        name="legacy-login",
    ),
    # The slash-less spelling, so that link does not detour through
    # CommonMiddleware's APPEND_SLASH redirect first.
    path(
        "accounts/login",
        RedirectView.as_view(
            pattern_name="login",
            permanent=False,
            query_string=True,
        ),
    ),
    path("accounts/", include("accounts.urls")),
    path(r"health/", HealthCheckView.as_view()),
    path(r"health/version/", HealthVersionView.as_view(), name="health-version"),
    # Liveness for the separate SSE worker (see deployed/docker-compose*.yaml).
    path(
        r"health/stream/",
        liveticker_stream_health,
        name="liveticker-stream-health",
    ),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

if getattr(settings, "DEBUG_TOOLBAR", False):
    import debug_toolbar

    urlpatterns = [
        # path('silk/', include('silk.urls', namespace='silk')),
        path("__debug__/", include(debug_toolbar.urls)),
    ] + urlpatterns

from django.urls import path
from django.views.generic import RedirectView

import core.years  # noqa: F401 - registers <year:...>

from officials.account_link import LINK_ACCOUNT_URL_NAME, LinkAccountView
from officials.course_signup_views import CourseSignupSyncView
from officials.constants import OFFICIALS_STATISTICS, OFFICIALS_STATISTICS_FOR_SEASON
from officials.views import (
    AllTeamsCardListView,
    OfficialsStatisticsView,
    OfficialsTeamListView,
    OfficialsTeamOfficiatedGamesView,
    GameOfficialListView,
    AddExternalGameOfficialUpdateView,
    AddInternalGameOfficialUpdateView,
    GameOfficialImportUploadView,
    GameOfficialImportConfirmView,
    MoodleReportView,
    OfficialProfileLicenseView,
    LegacyAssociationOfficialsCsvRedirectView,
    LegacyAssociationOfficialsRedirectView,
    OfficialProfileGamelistView,
    OfficialSignUpListView,
    MoodleLoginView,
    OfficialSignUpView,
    OfficialSignUpCancelView,
    OfficialSignupRemoveView,
    OfficialSignOutView,
    LicenseCheckForOfficials,
)
from officials.selfservice import (
    AddAssignmentView,
    ClaimGameOfficialView,
    DfflGameDeleteView,
    ExternalGameDeleteView,
    ExternalGameEditView,
    ExternalGameMultiAddView,
    MyAssignmentsView,
    UnassignGameOfficialView,
)

OFFICIALS_LIST_FOR_TEAM = "view-officials-list-for-team"
OFFICIALS_LIST_FOR_TEAM_AND_YEAR = "view-officials-list-for-team-and-year"
OFFICIALS_OFFICIATED_GAMES = "view-officials-officiated-games"
OFFICIALS_OFFICIATED_GAMES_TEAM_DASHBOARD = (
    "view-officials-officiated-games-team-dashboard"
)
OFFICIALS_LIST_FOR_ALL_TEAMS = "view-officials-list-for-all-teams"
OFFICIALS_LIST_FOR_ALL_TEAMS_AND_YEAR = "view-officials-list-for-all-teams-and-year"
OFFICIALS_GAME_OFFICIALS_APPEARANCE = "view-officials-game-officials-appearance"
OFFICIALS_GAME_OFFICIALS_MINE = "view-officials-game-officials-mine"
OFFICIALS_GAME_OFFICIALS_OPEN = "view-officials-game-officials-open"
OFFICIALS_MY_ASSIGNMENTS_NAV = "view-officials-my-assignments-navigation"
OFFICIALS_GAME_OFFICIALS_APPEARANCE_FOR_YEAR = (
    "view-officials-game-officials-appearance-for-year"
)
OFFICIALS_GAME_OFFICIALS_APPEARANCE_FOR_TEAM = (
    "view-officials-game-officials-appearance-for-team"
)
OFFICIALS_GAME_OFFICIALS_APPEARANCE_FOR_TEAM_AND_YEAR = (
    "view-officials-game-officials-appearance-for-team-and-year"
)
OFFICIALS_GAMEOFFICIAL_INTERNAL_CREATE = "view-officials-gameofficial-internal-create"
OFFICIALS_GAMEOFFICIAL_EXTERNAL_CREATE = "view-officials-gameofficial-external-create"
OFFICIALS_GAMEOFFICIAL_IMPORT_UPLOAD = "view-officials-gameofficial-import-upload"
OFFICIALS_GAMEOFFICIAL_IMPORT_CONFIRM = "view-officials-gameofficial-import-confirm"
OFFICIALS_LICENSE_CHECK = "view-officials-license-check"
OFFICIALS_MOODLE_REPORT = "view-officials-moodle-report"
OFFICIALS_COURSE_SIGNUP_SYNC = "view-officials-course-signup-sync"
OFFICIALS_PROFILE_LICENSE = "view-officials-profile-license"
OFFICIALS_PROFILE_GAMELIST = "view-officials-profile-gamelist"
OFFICIALS_ASSOCIATION_LIST = "view-officials-association-list"
OFFICIALS_ASSOCIATION_CSV = "view-officials-association-csv"
OFFICIALS_MOODLE_LOGIN = "view-officials-moodle-login"
OFFICIALS_SIGN_UP_LIST = "view-officials-sign-up-list"
OFFICIALS_SIGN_UP_FOR_GAMEDAY = "view-officials-sign-up-for-gameday"
OFFICIALS_SIGN_UP_CANCEL_FOR_GAMEDAY = "view-officials-sign-up-cancel-for-gameday"
OFFICIALS_SIGN_UP_REMOVE = "view-officials-sign-up-remove"
OFFICIALS_SIGN_OUT = "view-officials-sign-out"
OFFICIALS_SELF_SERVICE_CLAIM = "view-officials-selfservice-claim"
OFFICIALS_SELF_SERVICE_ADD_ASSIGNMENT = "view-officials-selfservice-add-assignment"
OFFICIALS_SELF_SERVICE_UNASSIGN = "view-officials-selfservice-unassign"
OFFICIALS_SELF_SERVICE_EXTERNAL_EDIT = "view-officials-selfservice-external-edit"
OFFICIALS_SELF_SERVICE_EXTERNAL_DELETE = "view-officials-selfservice-external-delete"
OFFICIALS_SELF_SERVICE_DFFL_DELETE = "view-officials-selfservice-dffl-delete"
OFFICIALS_SELF_SERVICE_EXTERNAL_MULTI_ADD = (
    "view-officials-selfservice-external-multi-add"
)
# OFFICIALS_STATISTICS / OFFICIALS_STATISTICS_FOR_SEASON live in
# officials/constants.py (imported above) since OfficialsStatisticsView
# also needs them and can't import from this module without a circular
# import - re-exported here so existing `from officials.urls import
# OFFICIALS_STATISTICS...` call sites keep working unchanged.

urlpatterns = [
    path(
        "statistics/",
        OfficialsStatisticsView.as_view(),
        name=OFFICIALS_STATISTICS,
    ),
    path(
        "statistics/<year:season>/",
        OfficialsStatisticsView.as_view(),
        name=OFFICIALS_STATISTICS_FOR_SEASON,
    ),
    path(
        "team/<int:pk>/list/",
        OfficialsTeamListView.as_view(),
        name=OFFICIALS_LIST_FOR_TEAM,
    ),
    path(
        "team/<int:pk>/list/<year:season>/",
        OfficialsTeamListView.as_view(),
        name=OFFICIALS_LIST_FOR_TEAM_AND_YEAR,
    ),
    path(
        "team/<int:pk>/officiated-games/<year:season>/",
        OfficialsTeamOfficiatedGamesView.as_view(),
        name=OFFICIALS_OFFICIATED_GAMES,
    ),
    path(
        "team/<int:pk>/officiated-games/<year:season>/team-dashboard/",
        OfficialsTeamOfficiatedGamesView.as_view(
            template_name="team_dashboard/_officials_tab_officiated_games_fragment.html"
        ),
        name="view-officials-officiated-games-team-dashboard",
    ),
    path(
        "team/all/list/",
        AllTeamsCardListView.as_view(),
        name=OFFICIALS_LIST_FOR_ALL_TEAMS,
    ),
    path(
        "einsaetze/",
        GameOfficialListView.as_view(),
        name=OFFICIALS_GAME_OFFICIALS_APPEARANCE,
    ),
    path(
        "einsaetze/meine/",
        GameOfficialListView.as_view(),
        {"mine": True},
        name=OFFICIALS_GAME_OFFICIALS_MINE,
    ),
    path(
        "einsaetze/offen/",
        GameOfficialListView.as_view(),
        {"open": True},
        name=OFFICIALS_GAME_OFFICIALS_OPEN,
    ),
    path(
        "meine-einsaetze/",
        MyAssignmentsView.as_view(),
        name=OFFICIALS_MY_ASSIGNMENTS_NAV,
    ),
    path(
        "einsaetze/<year:season>/",
        GameOfficialListView.as_view(),
        name=OFFICIALS_GAME_OFFICIALS_APPEARANCE_FOR_YEAR,
    ),
    path(
        "team/<int:pk>/gamelist/",
        GameOfficialListView.as_view(),
        name=OFFICIALS_GAME_OFFICIALS_APPEARANCE_FOR_TEAM,
    ),
    path(
        "team/<int:pk>/gamelist/<year:season>/",
        GameOfficialListView.as_view(),
        name=OFFICIALS_GAME_OFFICIALS_APPEARANCE_FOR_TEAM_AND_YEAR,
    ),
    path(
        "gameofficial/internal/create/",
        AddInternalGameOfficialUpdateView.as_view(),
        name=OFFICIALS_GAMEOFFICIAL_INTERNAL_CREATE,
    ),
    path(
        "gameofficial/external/create/",
        AddExternalGameOfficialUpdateView.as_view(),
        name=OFFICIALS_GAMEOFFICIAL_EXTERNAL_CREATE,
    ),
    path(
        "gameofficial/<int:pk>/claim/",
        ClaimGameOfficialView.as_view(),
        name=OFFICIALS_SELF_SERVICE_CLAIM,
    ),
    path(
        "gameofficial/add-assignment/",
        AddAssignmentView.as_view(),
        name=OFFICIALS_SELF_SERVICE_ADD_ASSIGNMENT,
    ),
    path(
        "gameofficial/<int:pk>/unassign/",
        UnassignGameOfficialView.as_view(),
        name=OFFICIALS_SELF_SERVICE_UNASSIGN,
    ),
    path(
        "external/<int:pk>/edit/",
        ExternalGameEditView.as_view(),
        name=OFFICIALS_SELF_SERVICE_EXTERNAL_EDIT,
    ),
    path(
        "external/<int:pk>/delete/",
        ExternalGameDeleteView.as_view(),
        name=OFFICIALS_SELF_SERVICE_EXTERNAL_DELETE,
    ),
    path(
        "gameofficial/<int:pk>/delete/",
        DfflGameDeleteView.as_view(),
        name=OFFICIALS_SELF_SERVICE_DFFL_DELETE,
    ),
    path(
        "external/multi-add/",
        ExternalGameMultiAddView.as_view(),
        name=OFFICIALS_SELF_SERVICE_EXTERNAL_MULTI_ADD,
    ),
    path(
        "gameofficial/import/upload/",
        GameOfficialImportUploadView.as_view(),
        name=OFFICIALS_GAMEOFFICIAL_IMPORT_UPLOAD,
    ),
    path(
        "gameofficial/import/confirm/",
        GameOfficialImportConfirmView.as_view(),
        name=OFFICIALS_GAMEOFFICIAL_IMPORT_CONFIRM,
    ),
    path(
        "licensecheck/<int:course_id>/",
        LicenseCheckForOfficials.as_view(),
        name=OFFICIALS_LICENSE_CHECK,
    ),
    path("moodle-report/", MoodleReportView.as_view(), name=OFFICIALS_MOODLE_REPORT),
    path(
        "moodle-courses/sync/",
        CourseSignupSyncView.as_view(),
        name=OFFICIALS_COURSE_SIGNUP_SYNC,
    ),
    path(
        "profile/<int:pk>/license/",
        OfficialProfileLicenseView.as_view(),
        name=OFFICIALS_PROFILE_LICENSE,
    ),
    path(
        "profile/<int:pk>/gamelist/<year:season>/",
        OfficialProfileGamelistView.as_view(),
        name=OFFICIALS_PROFILE_GAMELIST,
    ),
    path(
        "<str:abbr>/list/",
        LegacyAssociationOfficialsRedirectView.as_view(),
        name=OFFICIALS_ASSOCIATION_LIST,
    ),
    path(
        "<str:abbr>/list/csv/",
        LegacyAssociationOfficialsCsvRedirectView.as_view(),
        name=OFFICIALS_ASSOCIATION_CSV,
    ),
    path("login/", MoodleLoginView.as_view(), name=OFFICIALS_MOODLE_LOGIN),
    path(
        "login/link-account/",
        LinkAccountView.as_view(),
        name=LINK_ACCOUNT_URL_NAME,
    ),
    # Old links/bookmarks keep working: redirect to the canonical path while
    # carrying the ``?next=`` query string over (RedirectView appends it raw).
    path(
        "gameday/sign-up/login/",
        RedirectView.as_view(
            pattern_name=OFFICIALS_MOODLE_LOGIN,
            permanent=False,
            query_string=True,
        ),
    ),
    path(
        "gameday/sign-up/",
        OfficialSignUpListView.as_view(),
        name=OFFICIALS_SIGN_UP_LIST,
    ),
    path(
        "gameday/sign-up/<int:gameday>/add/",
        OfficialSignUpView.as_view(),
        name=OFFICIALS_SIGN_UP_FOR_GAMEDAY,
    ),
    path(
        "gameday/sign-up/<int:gameday>/cancel/",
        OfficialSignUpCancelView.as_view(),
        name=OFFICIALS_SIGN_UP_CANCEL_FOR_GAMEDAY,
    ),
    path(
        "gameday/sign-up/<int:gameday>/remove/<int:official>/",
        OfficialSignupRemoveView.as_view(),
        name=OFFICIALS_SIGN_UP_REMOVE,
    ),
    path(
        "gameday/sign-up/logout/",
        OfficialSignOutView.as_view(),
        name=OFFICIALS_SIGN_OUT,
    ),
]

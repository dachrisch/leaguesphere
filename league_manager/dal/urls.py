from django.urls import path

from league_manager.dal.views import ClubAutocompleteView, TeamAutocompleteView

DAL_TEAM_AUTOCOMPLETE = "dal-team-autocomplete"
DAL_CLUB_AUTOCOMPLETE = "dal-club-autocomplete"

urlpatterns = [
    path("team/", TeamAutocompleteView.as_view(), name=DAL_TEAM_AUTOCOMPLETE),
    path("club/", ClubAutocompleteView.as_view(), name=DAL_CLUB_AUTOCOMPLETE),
]

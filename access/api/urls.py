from django.urls import path

from access.api.views import MyLeaguesView, MyPermissionsView

urlpatterns = [
    path("leagues/", MyLeaguesView.as_view(), name="api-me-leagues"),
    path("permissions/", MyPermissionsView.as_view(), name="api-me-permissions"),
]

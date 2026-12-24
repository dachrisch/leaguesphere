from django.urls import path
from django.views.generic import RedirectView

from scorecard.views import ScorecardView

urlpatterns = [
    # Scorecard v2 is the default. The redirect is temporary (302) on purpose:
    # a permanent one would stay cached on field devices and could not be
    # rolled back.
    path(
        "",
        RedirectView.as_view(
            pattern_name="scorecard-v2-home", permanent=False, query_string=True
        ),
        name="scorecard-home",
    ),
    # Sunset: the old app stays reachable here as the fallback until it is
    # removed (docs/topics/features/legacy-app-sunset.md).
    path("v1/", ScorecardView.as_view(), name="scorecard-v1-home"),
]

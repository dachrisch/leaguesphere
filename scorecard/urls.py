from django.urls import path
from django.views.generic import RedirectView


def _to_v2():
    return RedirectView.as_view(
        pattern_name="scorecard-v2-home", permanent=False, query_string=True
    )


urlpatterns = [
    # Scorecard v2 is the only app. The redirect is temporary (302) on purpose:
    # a permanent one would stay cached on field devices.
    path("", _to_v2(), name="scorecard-home"),
    # Old links keep working and land on v2.
    path("v1/", _to_v2(), name="scorecard-v1-home"),
]

"""
Views for gameday_designer app.

The module is the import surface for ``urls.py`` and ``app_urls.py``; the
views themselves live in ``views_templates.py`` (templates, teams, config) and
``views_swiss.py`` (the Swiss tournament endpoints), and the write logic behind
the template actions lives in ``service/template_actions.py``.
"""

# Imported for the patch seam tests use
# (``gameday_designer.views.TemplateApplicationService.apply``); the class
# object is the same one the service module calls.
from gameday_designer.service.template_application_service import (  # noqa: F401
    TemplateApplicationService,
)
from gameday_designer.views_swiss import (
    SwissGenerateRoundView,
    SwissResetView,
    SwissRoundTimesView,
    SwissSetupView,
    SwissStandingsView,
)
from gameday_designer.views_templates import (
    ConfigView,
    LeagueTeamsView,
    ScheduleTemplateViewSet,
    TeamBulkCreationView,
    TeamCreationView,
    TemplatePagination,
    index,
)

__all__ = [
    "ConfigView",
    "LeagueTeamsView",
    "ScheduleTemplateViewSet",
    "SwissGenerateRoundView",
    "SwissResetView",
    "SwissRoundTimesView",
    "SwissSetupView",
    "SwissStandingsView",
    "TeamBulkCreationView",
    "TeamCreationView",
    "TemplatePagination",
    "index",
]

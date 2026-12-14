"""Pages around the Moodle course sign-ups."""

from datetime import date

from django.shortcuts import render
from django.utils.translation import gettext
from django.views import View

from officials.selfservice.policy import OfficialsManageMixin
from officials.service.moodle.course_signup_sync import sync_course_signups
from officials.service.moodle.moodle_api import MoodleApiException


def _sync_years() -> list[int]:
    """Next season's courses are held in winter, earlier years can be caught up."""
    year = date.today().year
    return [year - 2, year - 1, year, year + 1]


class CourseSignupSyncView(OfficialsManageMixin, View):
    """Staff copy one year's license course sign-ups from Moodle (read-only)."""

    template_name = "officials/course_signup_sync.html"

    def get(self, request, *args, **kwargs):
        return self._page(request)

    def post(self, request, *args, **kwargs):
        year = next(
            (y for y in _sync_years() if str(y) == request.POST.get("year")), None
        )
        if year is None:
            return self._page(request, status=400, error=gettext("Ungültiges Jahr."))
        try:
            result = sync_course_signups(year)
        except MoodleApiException as error:
            return self._page(
                request,
                year=year,
                error=gettext("Moodle-Fehler: %(code)s. Nichts wurde geändert.")
                % {"code": error},
            )
        return self._page(request, year=year, result=result)

    def _page(self, request, *, status=200, year=None, **context):
        context["years"] = _sync_years()
        context["selected_year"] = year or date.today().year
        return render(request, self.template_name, context, status=status)

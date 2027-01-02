"""Pages around the Moodle course sign-ups."""

import csv
from datetime import date

from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils.http import content_disposition_header
from django.utils.translation import gettext
from django.views import View

from core.authz import can
from core.authz.views import CanRequiredMixin
from gamedays.models import Association
from gamedays.permissions import authz_actor
from officials.api.serializers import OfficialSerializer
from officials.selfservice.policy import OfficialsManageMixin
from officials.service.association_officials import (
    association_legacy_check,
    license_filter_of,
    scoped_officials,
)
from officials.service.course_signups import add_course_signups
from officials.service.moodle.course_signup_sync import sync_course_signups
from officials.service.moodle.moodle_api import MoodleApiException

CSV_HEADER = [
    "Lizenznummer",
    "Team",
    "Name",
    "Lizenzstufe",
    "Möchte pfeifen?",
    "Gültig bis",
    "E-Mail",
    "Lizenzlehrgang",
]
# A spreadsheet runs a cell starting with one of these as a formula
FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r", "\n")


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


def _as_text(value) -> str:
    text = str(value)
    return f"'{text}" if text.startswith(FORMULA_STARTS) else text


class OfficialAssociationCsvView(CanRequiredMixin, View):
    """The association list as a file, for those who see its contact data."""

    can_action = "officials.manage"

    def get_can_object(self):
        self.association = get_object_or_404(
            Association.objects.exclude(abbr="OHNE"), slug=self.kwargs["slug"]
        )
        return self.association

    def get_can_league(self, league):
        return None

    def legacy_check(self) -> bool:
        user = self.request.user
        if not user.is_authenticated:
            return False
        if association_legacy_check(user, self.association.abbr):
            return True
        return can(authz_actor(self.request), "officials.manage", self.association)

    def get(self, request, *args, **kwargs):
        association = self.association
        today = date.today()
        license_filter = license_filter_of(request.GET.get("license"))
        officials = list(
            scoped_officials(
                association,
                today.year,
                actor=authz_actor(request),
                license_filter=license_filter,
            )
        )
        rows = OfficialSerializer(
            instance=officials, is_staff=True, fetch_email=True, many=True
        ).data
        add_course_signups(rows, officials, today)

        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = content_disposition_header(
            True, f"offizielle-{association.abbr}-{today.year}.csv"
        )
        response.write("\ufeff")  # so that Excel reads the umlauts
        writer = csv.writer(response, delimiter=";")
        writer.writerow(CSV_HEADER)
        for row in rows:
            writer.writerow(
                _as_text(value)
                for value in (
                    row["id"],
                    row["team"],
                    row["name"],
                    row["license"],
                    "Ja" if row["wants_to_whistle"] else "Nein",
                    row["valid_until"].strftime("%d.%m.%Y"),
                    row["email"],
                    ", ".join(signup.label for signup in row["courses"]),
                )
            )
        return response

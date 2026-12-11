from datetime import datetime

from django.conf import settings
from django.db.models.functions import ExtractYear
from django.http import HttpResponse
from django.shortcuts import render, get_object_or_404
from django.urls import reverse
from django.utils.text import get_valid_filename
from django.views import View
from django.views.generic import (
    DetailView,
)

from .constants import (
    MATCHREPORT_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE,
    MATCHREPORT_GAMEDAY_LIST_AND_YEAR,
    MATCHREPORT_GAMEDAY_LIST_CSV_DOWNLOAD,
    MATCHREPORT_GAMEDAY_LIST_CSV_DOWNLOAD_AND_LEAGUE,
    REPORT_TABLE_RENDER_CONFIG,
)

from gamedays.models import Gameday
from core.authz import decide
from core.authz.views import actor_for
from matchreport.authz import (
    GamedayReportMixin,
    LeagueReportsMixin,
    PasscheckReportMixin,
)
from officials.service.officials_compliance_service import (
    compute_gameday_officials_compliance,
)
from .service.gameday_list_csv_service import build_gameday_list_csv
from .service.matchreport_service import MatchreportService


def _filtered_gamedays(year, league, only_violations, league_ids=None):
    """Shared by MatchreportGamedayListView and
    MatchreportGamedayListCsvDownloadView so the CSV download always
    reflects exactly the same year/league/only_violations selection
    currently shown on the page."""
    gamedays_qs = (
        Gameday.objects.select_related("league")
        .filter(date__year=year)
        .order_by("date")
    )
    if league:
        gamedays_qs = gamedays_qs.filter(league__name=league)
    if league_ids is not None:  # the reader's own leagues (R3-9)
        gamedays_qs = gamedays_qs.filter(league_id__in=league_ids)
    gamedays = list(gamedays_qs)

    compliance_by_gameday = compute_gameday_officials_compliance(
        [gameday.pk for gameday in gamedays]
    )
    if only_violations:
        gamedays = [
            gameday
            for gameday in gamedays
            if compliance_by_gameday[gameday.pk].violation_count > 0
        ]
    return gamedays, compliance_by_gameday


class MatchreportGamedayListView(LeagueReportsMixin, View):
    template_name = "matchreport/gameday_list.html"

    def get(self, request, **kwargs):
        year = kwargs.get("season", datetime.today().year)
        league = kwargs.get("league")
        only_violations = request.GET.get("only_violations") == "1"

        league_ids = self.report_league_ids()
        in_year = Gameday.objects.filter(date__year=year)
        if league_ids is not None:
            in_year = in_year.filter(league_id__in=league_ids)
        leagues = (
            in_year.values_list("league__name", flat=True)
            .distinct()
            .order_by("league__name")
        )
        gamedays, compliance_by_gameday = _filtered_gamedays(
            year, league, only_violations, league_ids
        )
        gameday_rows = [
            {"gameday": gameday, "compliance": compliance_by_gameday[gameday.pk]}
            for gameday in gamedays
        ]

        if league:
            csv_download_url = reverse(
                MATCHREPORT_GAMEDAY_LIST_CSV_DOWNLOAD_AND_LEAGUE,
                kwargs={"season": year, "league": league},
            )
        else:
            csv_download_url = reverse(
                MATCHREPORT_GAMEDAY_LIST_CSV_DOWNLOAD, kwargs={"season": year}
            )
        if only_violations:
            csv_download_url += "?only_violations=1"

        return render(
            request,
            self.template_name,
            {
                "gameday_rows": gameday_rows,
                "seasons": Gameday.objects.annotate(year=ExtractYear("date"))
                .values_list("year", flat=True)
                .distinct()
                .order_by("-year"),
                "selected_season": year,
                "leagues": leagues,
                "selected_league": league,
                "season_year_pattern": MATCHREPORT_GAMEDAY_LIST_AND_YEAR,
                "league_year_url_pattern": MATCHREPORT_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE,
                "csv_download_url": csv_download_url,
                "only_violations": only_violations,
            },
        )


class MatchreportGamedayDetailView(GamedayReportMixin, DetailView):
    template_name = "matchreport/gameday_detail.html"
    model = Gameday

    def get_context_data(self, **kwargs):
        context = super(MatchreportGamedayDetailView, self).get_context_data()
        gameday = context["gameday"]
        ms = MatchreportService.create(gameday.pk)
        render_configs = REPORT_TABLE_RENDER_CONFIG

        # Only readers of the report reach this view (``matchreport.read``,
        # R3-9; staff while the switch is off). Its pass-check and unmasked
        # official sections are decided per report on their own actions,
        # each answered by the legacy staff rule while its area is off.
        actor = actor_for(self.request)[0]
        is_staff = bool(self.request.user.is_staff)
        reads_names = decide(
            actor, "officials.read_unmasked", gameday, legacy=lambda: is_staff
        )
        reads_passchecks = decide(
            actor, "passcheck.read", gameday, legacy=lambda: is_staff
        )

        if "officials" in settings.INSTALLED_APPS:
            from officials.service.signup_service import OfficialSignupService

            officials = OfficialSignupService.get_signed_up_officials(
                gameday.pk, reads_names
            )
        else:
            officials = []

        passcheck_info_table = (
            """<p>Du hast keine Berechtigung diese Seite zu sehen!</p>"""
        )
        passcheck_player_data = {}
        if reads_passchecks:
            passcheck_info_table_df = ms.get_staff_passcheck_details()
            passcheck_info_table = (
                """<p>An diesem Spieltag gab es keine Passchecks</p>"""
            )
            if not passcheck_info_table_df.empty:
                passcheck_info_table = passcheck_info_table_df.to_html(**render_configs)
            passcheck_player_data = ms.get_passcheck_player_details(render_configs)

        # Only this detail view exposes the claim/unassign "Aktion" column. The
        # wrapper defaults to omitting it so the same report reused on the
        # public officials team list stays safe; it names officials, so it
        # follows the unmasked-names decision.
        gameday_match_reports = ms.get_gameday_match_reports(
            render_configs, include_official_actions=reads_names
        )

        officials_check_status = compute_gameday_officials_compliance([gameday.pk])[
            gameday.pk
        ]
        for game in gameday_match_reports:
            game["officials_violations"] = officials_check_status.game_violations.get(
                game["gameinfo_id"], []
            )

        context["report_reader"] = True  # the template's gate (R3-9)
        context["info"] = {
            "officials": officials,
            "passcheck_info_table": passcheck_info_table,
            "passcheck_player_data": passcheck_player_data,
            "gameday_match_reports": gameday_match_reports,
            "officials_check_status": officials_check_status,
        }

        return context


class MatchreportGamedayPasscheckDownloadView(PasscheckReportMixin, View):
    def get(self, request, pk, *args, **kwargs):
        gameday = get_object_or_404(Gameday, pk=pk)
        player_list = MatchreportService.create(gameday.pk).get_passcheck_player_list()

        csv_body = "﻿" + player_list.to_csv(index=False, sep=";")
        response = HttpResponse(csv_body, content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = (
            f'attachment; filename="passcheck_spieler_{gameday.pk}.csv"'
        )
        return response


class MatchreportGamedayListCsvDownloadView(LeagueReportsMixin, View):
    def get(self, request, season, league=None):
        only_violations = request.GET.get("only_violations") == "1"
        gamedays, compliance_by_gameday = _filtered_gamedays(
            season, league, only_violations, self.report_league_ids()
        )

        csv_body = "﻿" + build_gameday_list_csv(gamedays, compliance_by_gameday)
        response = HttpResponse(csv_body, content_type="text/csv; charset=utf-8")
        # get_valid_filename strips characters (e.g. a literal '"') that
        # would otherwise break out of the quoted Content-Disposition
        # filename - `league` comes straight from the URL path segment.
        filename = get_valid_filename(
            f"spielberichte_{season}" + (f"_{league}" if league else "")
        )
        response["Content-Disposition"] = f'attachment; filename="{filename}.csv"'
        return response

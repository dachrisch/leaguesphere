from datetime import datetime

from django.db.models.functions import ExtractYear
from django.http import Http404, HttpResponse
from django.shortcuts import render, get_object_or_404
from django.urls import reverse
from django.utils.text import get_valid_filename
from django.utils.translation import gettext as _
from django.views import View

from .constants import (
    MATCHREPORT_GAME_DETAIL,
    MATCHREPORT_GAMEDAY_DETAIL,
    MATCHREPORT_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE,
    MATCHREPORT_GAMEDAY_LIST_AND_YEAR,
    MATCHREPORT_GAMEDAY_LIST_CSV_DOWNLOAD,
    MATCHREPORT_GAMEDAY_LIST_CSV_DOWNLOAD_AND_LEAGUE,
    PRINT_ROSTER_ROWS,
)

from gamedays.models import Gameday
from matchreport.authz import (
    GamedayReportMixin,
    LeagueReportsMixin,
    PasscheckReportMixin,
    report_permissions,
)
from officials.service.officials_compliance_service import (
    compute_gameday_officials_compliance,
)
from .service.gameday_list_csv_service import build_gameday_list_csv
from .service.matchreport_service import (
    MatchreportService,
    translated_passcheck_headers,
)
from .service.report_data import GamedayReport, GameReport, load_gameday_report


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


def _report_context(request, pk) -> dict:
    """What both screen pages show: the gameday's report, as far as this
    reader may see it."""
    gameday = get_object_or_404(Gameday.objects.select_related("league"), pk=pk)
    permissions = report_permissions(request, gameday)
    return {
        "report": load_gameday_report(
            gameday, rosters=permissions.passchecks, names=permissions.names
        ),
        "permissions": permissions,
    }


def _game_or_404(report: GamedayReport, game_pk: int) -> GameReport:
    # looked up among the gameday's games only: access to one gameday must not
    # open the games of another
    game = report.game(game_pk)
    if game is None:
        raise Http404
    return game


def _sides(report: GamedayReport, game: GameReport) -> list[dict]:
    return [
        {
            "label": label,
            "team": side,
            "players": report.players_of(side.team_id),
            "sideline": report.sideline_of(side.team_id),
            "passchecks": report.passchecks_of(side.team_id),
        }
        for label, side in (
            (_("matchreport.sides.home"), game.home),
            (_("matchreport.sides.away"), game.away),
        )
    ]


def _print_sheet(report: GamedayReport, game: GameReport) -> dict:
    """What one printed Spielberichtsbogen shows."""
    sides = _sides(report, game)
    for side in sides:
        side["blank_rows"] = range(PRINT_ROSTER_ROWS - len(side["players"]))
    referees = [row.name for row in game.officials if row.position == "Referee"]
    return {
        "game": game,
        "sides": sides,
        "referee": referees[0] if referees else "",
    }


def _back_url(request, url_name: str, *args) -> str:
    extern = "?isExtern=1" if request.GET.get("isExtern") else ""
    return reverse(url_name, args=args) + extern


class MatchreportGamedayDetailView(GamedayReportMixin, View):
    """Spieltagsbericht."""

    def get(self, request, pk):
        return render(
            request,
            "matchreport/gameday_detail.html",
            _report_context(request, pk),
        )


class MatchreportGameDetailView(GamedayReportMixin, View):
    """Spielberichtsbogen of one game."""

    def get(self, request, pk, game_pk):
        context = _report_context(request, pk)
        report = context["report"]
        game = _game_or_404(report, game_pk)

        index = game.number - 1
        context["game"] = game
        context["previous_game"] = report.games[index - 1] if index else None
        context["next_game"] = next(iter(report.games[index + 1 :]), None)
        context["sides"] = _sides(report, game)
        return render(request, "matchreport/game_detail.html", context)


class MatchreportGamedayPrintView(GamedayReportMixin, View):
    """Printable Spieltagsbericht; ``?games=all`` adds every game's sheet."""

    def get(self, request, pk):
        context = _report_context(request, pk)
        report = context["report"]
        games = report.games if request.GET.get("games") == "all" else []
        context["gameday_sheet"] = True
        context["sheets"] = [_print_sheet(report, game) for game in games]
        context["back_url"] = _back_url(request, MATCHREPORT_GAMEDAY_DETAIL, pk)
        return render(request, "matchreport/print/base.html", context)


class MatchreportGamePrintView(GamedayReportMixin, View):
    """Printable Spielberichtsbogen of one game."""

    def get(self, request, pk, game_pk):
        context = _report_context(request, pk)
        report = context["report"]
        context["sheets"] = [_print_sheet(report, _game_or_404(report, game_pk))]
        context["back_url"] = _back_url(request, MATCHREPORT_GAME_DETAIL, pk, game_pk)
        return render(request, "matchreport/print/base.html", context)


class MatchreportGamedayPasscheckDownloadView(PasscheckReportMixin, View):
    def get(self, request, pk, *args, **kwargs):
        gameday = get_object_or_404(Gameday, pk=pk)
        player_list = MatchreportService.create(gameday.pk).get_passcheck_player_list()
        player_list.columns = translated_passcheck_headers()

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

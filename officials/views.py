import json
import logging
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from urllib.parse import urlencode

from django.contrib import messages
from django.core.cache import cache, caches
from django.core.paginator import Paginator, PageNotAnInteger, EmptyPage
from django.db.models import Subquery, OuterRef, Q
from django.db.models.signals import post_delete, post_save
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.html import format_html, format_html_join
from django.utils.translation import gettext as _
from django.views import View
from django.views.decorators.cache import cache_page
from requests import RequestException

from gamedays.models import Team, Gameinfo, GameOfficial, Gameresult
from core.serializer_utils import Obfuscator
from core.authz import decide
from core.serializer_utils import reveals_official_names
from django.utils.functional import SimpleLazyObject
from gamedays.permissions import authz_actor
from officials.api.serializers import (
    GameOfficialAllInfoSerializer,
    OfficialSerializer,
    OfficialGamelistSerializer,
)
from officials.constants import (
    MOODLE_REMEMBER_COOKIE,
    OFFICIALS_STATISTICS_FOR_SEASON,
)
from officials.forms import (
    AddExternalGameOfficialEntryForm,
    AddInternalGameOfficialEntryForm,
)
from officials.models import Official
from officials.service.association_resolution import UnknownAssociationError
from officials.service.association_summary import summarize_association
from officials.service.course_signups import (
    add_course_signups,
    add_team_ids,
    association_officials,
    last_course_sync,
)
from officials.service.boff_license_calculation import LicenseStrategy
from officials.service.moodle.moodle_service import MoodleService
from officials.service.name_masking import GameRef, reveal_rows
from officials.service.official_service import OfficialService
from officials.service.officials_repository_service import OfficialsRepositoryService
from officials.identity import (
    moodle_official_id,
)
from officials.selfservice import (
    ADD_ASSIGNMENT_URL_NAME,
    CLAIM_URL_NAME,
    UNASSIGN_URL_NAME,
    acting_official_id,
    can_edit_official,
    can_take_over_typed_name,
    delete_remember_cookie,
    name_matches_official,
    restore_moodle_session,
    selfservice_banner_context,
    set_remember_cookie,
)
from officials.selfservice.policy import (
    OfficialsDeptMixin,
    OfficialsManageMixin,
    is_officials_staff,
)

logger = logging.getLogger(__name__)

_set_remember_cookie = set_remember_cookie


def _team(team_id):
    """The team, loaded only when a rule reads it (``None`` when missing)."""
    return SimpleLazyObject(lambda: Team.objects.filter(pk=team_id).first())


def _team_reveals(request, team) -> bool:
    """Official names of a team unmasked (R3-7): ``officials.read_unmasked`` on
    the team (its team managers, D37; its league's admin; the coordinator).
    Legacy: staff, or the team's shared account."""
    user = request.user
    return reveals_official_names(
        authz_actor(request),
        team,
        legacy=lambda: user.is_staff or getattr(team, "name", None) == user.username,
    )


def _department_reveals(request, legacy) -> bool:
    """Every official unmasked across leagues: ``officials.manage`` (D13, D38),
    decided without a league like the department's pages. An anonymous visitor
    never (no grant; every legacy rule refuses it)."""
    if not request.user.is_authenticated:
        return False
    return decide(authz_actor(request), "officials.manage", legacy=legacy)


_delete_remember_cookie = delete_remember_cookie


class AllTeamsCardListView(View):
    """Every team with its officials' licence counts: no names (D3)."""

    public_read = True
    template_name = "officials/all_teams_card_list.html"

    def get(self, request, **kwargs):
        context = OfficialService().get_all_teams_with_license_breakdown()
        return render(request, self.template_name, context)


class OfficialsStatisticsView(View):
    """The officials leaderboard of a season.

    Public read (D3): names are masked unless the visitor reads every official
    unmasked (``officials.manage``, R3-7, D38).
    """

    public_read = True
    template_name = "officials/statistics.html"
    YEARS_CACHE_KEY = "officials_statistics_years"

    def get(self, request, **kwargs):
        season = kwargs.get("season", datetime.today().year)
        is_staff = _department_reveals(request, lambda: request.user.is_staff)
        officials_repository_service = OfficialsRepositoryService()
        statistics = officials_repository_service.get_officials_statistics_for_season(
            season
        )
        officials_without_external = statistics["without_external"]
        officials_with_external = statistics["with_external"]

        # An official can appear in both lists (they're the same
        # underlying rows, just re-ranked/re-cut), so set this once per
        # list rather than trying to de-duplicate - harmless either way.
        for official in officials_without_external + officials_with_external:
            official.display_name = Obfuscator.reveal_unless_obfuscated(
                is_staff, official.first_name, official.last_name
            )
        years = self._get_years()

        return render(
            request,
            self.template_name,
            {
                "season": season,
                "years": years,
                "url_pattern": OFFICIALS_STATISTICS_FOR_SEASON,
                "officials_list_without_external": officials_without_external,
                "officials_list_with_external": officials_with_external,
            },
        )

    @classmethod
    def _get_years(cls):
        """
        Distinct years with at least one recorded GameOfficial - only
        used to populate the year-picker, so it's cached at the query
        level (not a full-page cache_page, since the page's content
        itself varies by is_staff) to avoid an unfiltered full-table
        scan on every single request to this public page.
        """
        years = cache.get(cls.YEARS_CACHE_KEY)
        if years is None:
            years = sorted(
                GameOfficial.objects.all()
                .values_list("gameinfo__gameday__date__year", flat=True)
                .distinct(),
                reverse=True,
            )
            cache.set(cls.YEARS_CACHE_KEY, years, timeout=60 * 60 * 24)
        return years


class OfficialsTeamListView(View):
    """A team's officials with their licences.

    Public read (D3): names are unmasked for those who read the team's
    officials (``officials.read_unmasked`` on the team, R3-7, D37).
    """

    public_read = True
    model = Official
    template_name = "officials/officials_list.html"

    def get(self, request, **kwargs):
        team_id = kwargs.get("pk")
        year = kwargs.get("season", datetime.today().year)
        official_service = OfficialService()
        try:
            context = official_service.get_all_officials_with_team_infos(
                team_id,
                year,
                _team_reveals(request, _team(team_id)),
            )
        except Team.DoesNotExist:
            raise Http404(_("officials.views.team_not_found"))

        # Officiated-games section: visible to any logged-in user other than
        # someone in the middle of the separate Moodle-officials-login
        # session flow (MOODLE_LOGGED_IN_USER) - no team-account matching,
        # no staff exclusion. The (comparatively expensive - see
        # matchreport/service/officiated_games_service.py's module docstring) query work only runs
        # when the section will actually be shown.
        context["show_officiated_games"] = (
            request.user.is_authenticated and acting_official_id(request) is None
        )
        if context["show_officiated_games"]:
            from officials.service.officiated_games import team_officiated_games

            # Only staff get the renderer's claim/unassign "Aktion" column,
            # and its ?next= points back at this exact team-list URL (which
            # may or may not carry a season) so confirm/cancel return here.
            context["officiated_games"] = team_officiated_games(
                team_id,
                year,
                include_official_actions=is_officials_staff(request),
                next_path=request.path,
            )

        return render(
            request,
            self.template_name,
            context,
        )


GAME_OFFICIALS_LIST_CACHE_SECONDS = 60 * 60 * 24
# The public list's cache is versioned: a GameOfficial write bumps the version
# (R4-3), so only this page's cached copies go stale, not the whole cache. The
# version lives in the shared file-backed cache (the default cache is per
# worker, and production runs several), so every worker sees the bump.
GAME_OFFICIALS_LIST_CACHE_VERSION = "officials_game_officials_list_cache_version"
LEAGUE_ID_C = "gameinfo__gameday__league_id"


def _officials_list_version_cache():
    return caches["snapshot"]


def _game_officials_list_cache_prefix() -> str:
    version = _officials_list_version_cache().get(GAME_OFFICIALS_LIST_CACHE_VERSION, 0)
    return f"game-officials-list-{version}"


def invalidate_game_officials_list_cache() -> None:
    """Drop the public officials list on every worker (R4-3)."""
    shared = _officials_list_version_cache()
    try:
        shared.incr(GAME_OFFICIALS_LIST_CACHE_VERSION)
    except ValueError:  # no version yet: any value newer than "0" will do
        shared.set(GAME_OFFICIALS_LIST_CACHE_VERSION, 1, None)


def _revealed_rows(actor, raw_rows, team_name, is_staff) -> dict:
    """Which list rows show the official's name (R3-7): per game, decided by
    ``name_masking.reveal_rows``. Legacy: staff, or the shared account of the
    officiating team or of the official's team."""
    S = GameOfficialAllInfoSerializer
    by_id = {raw[S.ID_C]: raw for raw in raw_rows}
    games = {
        key: GameRef(
            game_id=raw[S.GAMEINFO_ID_C],
            gameday_id=raw[S.GAMEDAY_ID_C],
            gameday_date=raw[S.GAMEDAY_DATE_C],
            league_id=raw[LEAGUE_ID_C],
            officiating_team_id=raw[S.GAMEINFO_OFFICIALS_ID_C],
        )
        for key, raw in by_id.items()
    }

    def legacy(key) -> bool:
        raw = by_id[key]
        return (
            is_staff
            or team_name == raw[S.GAMEINFO_OFFICIALS_TEAM_NAME_C]
            or team_name == raw[S.OFFICIAL_TEAM_NAME_C]
        )

    return reveal_rows(actor, games, legacy)


class GameOfficialListView(View):
    """Every game official of a season (or a team), with the self-service
    actions.

    Public read (D3): names are masked per game unless the visitor reads that
    game's officials unmasked (``officials.service.name_masking``, R3-7). It
    restores the visitor's own remember-me session, as every self-service
    page does, and writes nothing else.
    """

    public_read = True
    template_name = "officials/game_officials_list.html"

    def get(self, request, **kwargs):
        # Only the logged-out page may come from the shared cache. Everything
        # with a session (staff, Moodle official, team account) or a
        # remember-me cookie is rendered per visitor, so one visitor's
        # banner/buttons can never be stored and served to another.
        if (
            request.user.is_authenticated
            or acting_official_id(request)
            or request.COOKIES.get(MOODLE_REMEMBER_COOKIE)
        ):
            return self._render(request, **kwargs)
        return cache_page(
            GAME_OFFICIALS_LIST_CACHE_SECONDS,
            key_prefix=_game_officials_list_cache_prefix(),
        )(self._render)(request, **kwargs)

    def _render(self, request, **kwargs):
        restored = restore_moodle_session(request)
        # R2-2: only a Moodle sign-in slides the session; an account acting
        # through its Official.user link keeps its Django session expiry.
        if restored.official_id is not None and moodle_official_id(request):
            # Sliding ~2h session on the self-service pages.
            request.session.set_expiry(7200)
            request.session.modified = True
        year_str = kwargs.get("season", datetime.today().year)
        year = int(year_str) if year_str else None
        team_id = kwargs.get("pk")
        try:
            team_id = int(team_id) if team_id else None
        except ValueError:
            team_id = None
        game_officials = GameOfficial.objects.filter(
            gameinfo__gameday__date__year=year
        ).exclude(position="Scorecard Judge")
        if team_id:
            team = get_object_or_404(Team, pk=team_id).description
            game_officials = game_officials.filter(
                Q(gameinfo__officials__pk=team_id, official=None)
                | Q(official__team__pk=team_id)
            )
            years = (
                GameOfficial.objects.filter(
                    Q(gameinfo__officials__pk=team_id, official=None)
                    | Q(official__team__pk=team_id)
                )
                .values_list("gameinfo__gameday__date__year", flat=True)
                .distinct()
            )
        else:
            years = (
                GameOfficial.objects.all()
                .values_list("gameinfo__gameday__date__year", flat=True)
                .distinct()
            )
            team = None
        acting = acting_official_id(request)
        acting_official = (
            Official.objects.filter(pk=acting).first() if acting is not None else None
        )
        # The canonical /einsaetze/meine/ route passes mine=True as a URL
        # kwarg; ?mine=1 stays supported for existing links/bookmarks. Both
        # only apply to someone with an acting Moodle official.
        mine = (
            kwargs.get("mine", False) or request.GET.get("mine") == "1"
        ) and acting_official is not None
        if mine:
            # Own mapped rows plus unassigned rows whose typed name looks like
            # this official. The name match is a Python-side best effort (see
            # name_matches_official), so the SQL side only narrows by pk.
            matching_open_ids = [
                row.pk
                for row in game_officials.filter(official__isnull=True).only(
                    "pk", "name"
                )
                if name_matches_official(row.name, acting_official)
            ]
            game_officials = game_officials.filter(
                Q(official_id=acting_official.pk) | Q(pk__in=matching_open_ids)
            )
        # The canonical /einsaetze/offen/ route passes open=True as a URL
        # kwarg; ?open=1 stays supported for existing links/bookmarks. Like
        # the mine filter, it intersects with the other filter above, so the
        # composable query-param form (?mine=1&open=1) keeps working.
        open_filter = bool(kwargs.get("open")) or request.GET.get("open") == "1"
        if open_filter:
            game_officials = game_officials.filter(official__isnull=True)
        game_officials = game_officials.order_by("gameinfo__gameday__date")
        is_staff = request.user.is_staff
        team_name = request.user.username
        # claim/unassign actions: the self-service gate's answer (R3-6)
        acts_for_others = is_officials_staff(request)

        paginator = Paginator(game_officials, 1000)
        page = request.GET.get("page")
        try:
            game_officials_page = paginator.page(page)
        except PageNotAnInteger:
            game_officials_page = paginator.page(1)
        except EmptyPage:
            game_officials_page = paginator.page(paginator.num_pages)
        game_officials_object_list = game_officials_page.object_list.annotate(
            home=self._get_subquery(is_home=True),
            away=self._get_subquery(is_home=False),
        )
        from officials.urls import (
            OFFICIALS_GAME_OFFICIALS_APPEARANCE_FOR_TEAM_AND_YEAR,
            OFFICIALS_GAME_OFFICIALS_APPEARANCE_FOR_YEAR,
        )

        url_pattern = (
            OFFICIALS_GAME_OFFICIALS_APPEARANCE_FOR_TEAM_AND_YEAR
            if team_id
            else OFFICIALS_GAME_OFFICIALS_APPEARANCE_FOR_YEAR
        )
        base_kwargs = {"season": year}
        if team_id:
            base_kwargs["pk"] = team_id
        base_url = reverse(url_pattern, kwargs=base_kwargs)

        def filter_url(*, want_mine=False, want_open=False) -> str:
            params = {}
            if want_mine:
                params["mine"] = "1"
            if want_open:
                params["open"] = "1"
            return f"{base_url}?{urlencode(params)}" if params else base_url

        context = {
            "season": year,
            "team": team,
            "team_id": team_id,
            "years": sorted(years, reverse=True),
            "url_pattern": url_pattern,
            # Toggles stay on the current season/team URL and compose with
            # the other filter, instead of jumping to the season-less
            # canonical routes (which dropped both).
            "mine_on_url": filter_url(want_mine=True, want_open=open_filter),
            "mine_off_url": filter_url(want_open=open_filter),
            "open_on_url": filter_url(want_mine=mine, want_open=True),
            "open_off_url": filter_url(want_mine=mine),
            "year_query": filter_url(want_mine=mine, want_open=open_filter).partition(
                "?"
            )[2],
            "pk": team_id,
            "object_list": self._rows_with_flags(
                game_officials_object_list,
                team_name=team_name,
                is_staff=is_staff,
                acts_for_others=acts_for_others,
                acting_official=acting_official,
                actor=authz_actor(request),
            ),
            "mine_filter": mine,
            "open_filter": open_filter,
            "claim_url_name": CLAIM_URL_NAME,
            "add_assignment_url": reverse(ADD_ASSIGNMENT_URL_NAME),
            "unassign_url_name": UNASSIGN_URL_NAME,
            "page_obj": game_officials_page,
        }
        context.update(selfservice_banner_context(request))
        response = render(request, self.template_name, context)
        if restored.cookie_value:
            _set_remember_cookie(response, restored.cookie_value)
        return response

    @staticmethod
    def _rows_with_flags(
        game_officials_object_list,
        *,
        team_name,
        is_staff,
        acting_official,
        acts_for_others,
        actor,
    ):
        raw_rows = list(
            game_officials_object_list.values(
                *GameOfficialAllInfoSerializer.ALL_VALUE_FIELDS, LEAGUE_ID_C
            )
        )
        rows = GameOfficialAllInfoSerializer(
            instance=raw_rows,
            revealed=_revealed_rows(actor, raw_rows, team_name, is_staff),
            many=True,
        ).data
        for raw, row in zip(raw_rows, rows):
            row_official_id = int(row["official_id"]) if row["official_id"] else None
            row["is_own_row"] = (
                acting_official is not None and row_official_id == acting_official.pk
            )
            # The typed name, not the obfuscated display name: matching the
            # obfuscated one ("M****M****") could never equal a real name.
            row["is_own_open_row"] = (
                acting_official is not None
                and row_official_id is None
                and name_matches_official(raw["name"], acting_official)
            )
            # Claim/takeover links must match the write gate: a Moodle
            # official needs the full typed name on the row, mapped or not,
            # and a mapped row whose current owner already fits that name is
            # not offered for takeover. Using the tolerant name_matches_
            # official here would offer a button the write then refuses.
            current_owner = (
                SimpleNamespace(
                    first_name=raw.get("official__first_name"),
                    last_name=raw.get("official__last_name"),
                )
                if row_official_id is not None
                else None
            )
            row["can_reclaim"] = acts_for_others or (
                acting_official is not None
                and can_take_over_typed_name(
                    raw["name"], acting_official, current_owner
                )
            )
            if row["is_own_row"]:
                # The visitor's own row shows the name; every other row keeps
                # the obfuscated form.
                row["name"] = (
                    f"{row['official_first_name']} {row['official_last_name']}"
                )
        return rows

    # noinspection PyMethodMayBeStatic
    def _get_subquery(self, is_home: bool):
        return Subquery(
            Gameresult.objects.filter(
                gameinfo=OuterRef("gameinfo"), isHome=is_home
            ).values("team__description")[:1]
        )


class AddInternalGameOfficialUpdateView(OfficialsManageMixin, View):
    form_class = AddInternalGameOfficialEntryForm
    template_name = "officials/internal_gameofficial_form.html"

    def get(self, request):
        return render(
            request, self.template_name, {"form": AddInternalGameOfficialEntryForm()}
        )

    def post(self, request):
        entry_lines = []
        current_line = []
        form = AddInternalGameOfficialEntryForm(request.POST)
        data = form.data.copy()
        all_lines = data.get("entries", "").splitlines()
        try:
            while all_lines:
                current_line = all_lines.pop(0)
                result = [x.strip() for x in current_line.split(",")]
                entry_lines.append(OfficialService.create_game_official_entry(result))
        except (TypeError, ValueError) as error:
            error_message = error.args[0]
            all_lines = [current_line] + all_lines
            if "positional arguments" in error_message:
                form.add_error(
                    "entries",
                    _("officials.views.too_many_entries"),
                )
            else:
                form.add_error("entries", error_message)
        # noinspection PyUnresolvedReferences
        except Gameinfo.DoesNotExist:
            all_lines = [current_line] + all_lines
            form.add_error("entries", _("officials.import.gameinfo_not_found"))
        except Official.DoesNotExist:
            all_lines = [current_line] + all_lines
            form.add_error("entries", _("officials.import.official_not_found"))

        if form.is_valid():
            messages.success(
                self.request,
                format_html(
                    "{}<br>{}",
                    _("officials.views.entries_created"),
                    format_html_join("<br>", "{}", ((line,) for line in entry_lines)),
                ),
            )
        data["entries"] = "\n".join(all_lines)
        form.data = data
        return render(request, self.template_name, {"form": form})


EXTERNAL_MANUAL_ENTRY_FIELDS = (
    "official_id",
    "number_games",
    "date",
    "position",
    "association",
    "halftime_duration",
)


class AddExternalGameOfficialUpdateView(OfficialsManageMixin, View):
    """Manual, no-upload fallback for the "außerhalb DFFL" branch -
    mirrors AddInternalGameOfficialUpdateView's line-per-entry, per-line
    error handling exactly. Builds a dict (not a positional tuple) since
    OfficialService.create_external_official_entry takes one, unlike
    create_game_official_entry's positional list."""

    form_class = AddExternalGameOfficialEntryForm
    template_name = "officials/external_gameofficial_form.html"

    def get(self, request):
        return render(request, self.template_name, {"form": self.form_class()})

    def post(self, request):
        entry_lines = []
        current_line = []
        form = self.form_class(request.POST)
        data = form.data.copy()
        all_lines = data.get("entries", "").splitlines()
        official_service = OfficialService()
        try:
            while all_lines:
                current_line = all_lines.pop(0)
                values = [x.strip() for x in current_line.split(",")]
                if len(values) != len(EXTERNAL_MANUAL_ENTRY_FIELDS):
                    raise TypeError(
                        _("officials.views.row_value_count")
                        % {"count": len(EXTERNAL_MANUAL_ENTRY_FIELDS)}
                    )
                entry_lines.append(
                    official_service.create_external_official_entry(
                        dict(zip(EXTERNAL_MANUAL_ENTRY_FIELDS, values))
                    )
                )
        except (TypeError, ValueError, UnknownAssociationError) as error:
            all_lines = [current_line] + all_lines
            form.add_error("entries", _entry_error_message(error))
        except Official.DoesNotExist:
            all_lines = [current_line] + all_lines
            form.add_error("entries", _("officials.import.official_not_found"))

        if form.is_valid():
            messages.success(
                self.request,
                format_html(
                    "{}<br>{}",
                    _("officials.views.entries_created"),
                    format_html_join("<br>", "{}", ((line,) for line in entry_lines)),
                ),
            )
        data["entries"] = "\n".join(all_lines)
        form.data = data
        return render(request, self.template_name, {"form": form})


# Phase 3 Layer 3: import orchestration lives in its own module; re-export
# every moved name so ``officials/urls.py`` and callers stay unchanged.
from .import_views import (  # noqa: F401
    OFFICIALS_IMPORT_SESSION_KEY,
    STATUS_TO_GROUP,
    IMPORT_ERROR_MESSAGE_LIMIT,
    _external_suggestion_to_initial,
    _internal_fix_suggestion_to_initial,
    _entry_error_message,
    _import_row_error_message,
    GameOfficialImportUploadView,
    _group_by_status,
    _association_resolver,
    _external_row_data,
    _internal_row_data,
    _parse_iso_date,
    _selected_ids,
    GameOfficialImportConfirmView,
)


class LicenseCheckForOfficials(OfficialsDeptMixin, View):
    template_name = "officials/license_check.html"

    def get(self, request, *args, **kwargs):
        course_id = kwargs.get("course_id")
        official_service = OfficialService()
        from officials.urls import (
            OFFICIALS_LIST_FOR_ALL_TEAMS,
            OFFICIALS_PROFILE_GAMELIST,
        )

        try:
            officials_list, course = official_service.get_game_count_for_license(
                course_id
            )
        except RequestException as error:
            # Moodle is not configured (MissingSchema) or cannot be reached.
            # Only the kind is logged: the message carries the token in its URL.
            logger.warning("License check without Moodle: %s", type(error).__name__)
            messages.error(request, _("officials.license_check.moodle_unavailable"))
            return redirect(OFFICIALS_LIST_FOR_ALL_TEAMS)
        except IndexError:
            raise Http404(_("officials.license_check.course_not_found")) from None
        license_id = course.get_license_id()
        context = {
            "license_requirements": LicenseStrategy.COURSE_MAPPING(license_id),
            "license_id": license_id,
            "course_date": course.get_date(),
            "year_before_course_date": course.get_date() - timedelta(days=365),
            "profile_url": OFFICIALS_PROFILE_GAMELIST,
            "officials_list": officials_list,
        }
        return render(request, self.template_name, context)


class MoodleReportView(OfficialsDeptMixin, View):
    template_name = "officials/moodle_report.html"

    def get(self, request, *args, **kwargs):
        course_ids = request.GET.get("ids")
        ignore_year_raw = request.GET.get("ignoreYear", "false").lower()
        ignore_year = ignore_year_raw == "true"
        moodle_service = MoodleService()
        result = moodle_service.update_licenses(course_ids, ignore_year)
        context = {"time": result[1], "result": json.dumps(result[0], indent=4)}
        return render(request, self.template_name, context)


class OfficialProfileLicenseView(View):
    """An official's licence profile.

    Public read (D3): the name is unmasked for those who read the official's
    team unmasked (R3-7).
    """

    public_read = True
    template_name = "officials/profile_license.html"

    def get(self, request, *args, **kwargs):
        license_id = kwargs.get("pk")
        official = get_object_or_404(Official, id=license_id)
        return render(
            request,
            self.template_name,
            {
                "official_info": OfficialSerializer(
                    instance=official,
                    is_staff=reveals_official_names(
                        authz_actor(request),
                        SimpleLazyObject(lambda: official.team),
                        legacy=lambda: request.user.is_staff,
                    ),
                ).data
            },
        )


class OfficialProfileGamelistView(View):
    """An official's games of a season.

    Public read (D3): names are unmasked for those who read the official's
    team unmasked (R3-7) and for the official themselves. It restores the
    visitor's own remember-me session, as every self-service page does.
    """

    public_read = True
    template_name = "officials/profile_gamelist.html"

    def get(self, request, *args, **kwargs):
        restored = restore_moodle_session(request)
        # R2-2: not for an account acting through its Official.user link
        if restored.official_id is not None and moodle_official_id(request):
            request.session.set_expiry(7200)
            request.session.modified = True
        year = datetime.today().year
        season = kwargs.get("season", year)
        license_id = kwargs.get("pk")
        official = get_object_or_404(Official, id=license_id)
        official_info = OfficialGamelistSerializer(
            instance=official,
            season=season,
            is_staff=_team_reveals(request, official.team),
            # The Moodle session (or a restored remember-me cookie) pins the
            # visitor to one Official. On their own profile they may see all
            # values unobfuscated; everybody else keeps the obfuscated view.
            is_self=acting_official_id(request) == official.pk,
        ).data
        from officials.urls import OFFICIALS_PROFILE_GAMELIST

        context = {
            "url_pattern": OFFICIALS_PROFILE_GAMELIST,
            "pk": license_id,
            "team_id": official.team_id,
            "current_year": year,
            "years": official.gameofficial_set.all()
            .values_list("gameinfo__gameday__date__year", flat=True)
            .order_by("-gameinfo__gameday__date__year")
            .distinct(),
            "season": season,
            "official_info": official_info,
            "needed_games_for_license": 4
            - (
                official_info["external_games"]["number_games"]
                + official_info["dffl_games"]["number_games"]
            ),
        }
        context.update(selfservice_banner_context(request, official))
        context["can_edit_profile"] = can_edit_official(request, official.pk)
        response = render(request, self.template_name, context)
        if restored.cookie_value:
            _set_remember_cookie(response, restored.cookie_value)
        return response


class OfficialAssociationListView(View):
    """An association's licensed officials.

    Public read (D3): names and Moodle e-mails only for the officials
    coordinator (``officials.manage``, R3-7, D38); the association accounts
    get that preset through the seed, their username stays only in the
    legacy check.
    """

    public_read = True
    template_name = "officials/association_list.html"

    def get(self, request, *args, **kwargs):
        association_abbreviation = kwargs.get("abbr")
        officials = association_officials(
            association_abbreviation, datetime.today().year
        )
        # names, e-mails and course sign-ups
        reveals = _department_reveals(
            request,
            lambda: association_legacy_check(request.user, association_abbreviation),
        )
        context = {
            "association": association_abbreviation,
            "reveals": reveals,
            "result": OfficialSerializer(
                instance=officials,
                is_staff=reveals,
                fetch_email=True,
                many=True,
            ).data,
            "season": datetime.today().year,
        }
        add_team_ids(context["result"], officials)
        if reveals:
            add_course_signups(context["result"], officials, date.today())
            context["last_course_sync"] = last_course_sync(date.today())
        context["summary"] = summarize_association(
            context["result"], with_signups=reveals
        )
        return render(request, self.template_name, context)


def association_legacy_check(user, abbr: str) -> bool:
    """Staff, or the association's own account."""
    return user.is_staff or user.username == abbr


# The Moodle sign-in and the gameday signups live with the self-service; the
# names stay importable from here for ``officials/urls.py`` and callers.
from officials.selfservice.views.signup import (  # noqa: E402,F401
    NO_OFFICIAL_FOR_MOODLE_USER,
    CheckMoodleSessionMixin,
    MoodleLoginView,
    OfficialSignOutView,
    OfficialSignUpCancelView,
    OfficialSignUpListView,
    OfficialSignUpView,
    OfficialSignupRemoveView,
)


def _invalidate_game_officials_list_cache(sender, instance, **kwargs):
    """A crew change must not wait up to 24 h for the public list (R4-3).

    ``GameOfficialListView`` caches the logged-out list for a day under a
    versioned key prefix. Bumping the version drops exactly those cached
    copies on the next request; this replaces the staff "Clear cache" button
    (removed in R4-3) without clearing unrelated caches.
    """
    invalidate_game_officials_list_cache()


post_save.connect(
    _invalidate_game_officials_list_cache,
    sender=GameOfficial,
    dispatch_uid="officials.invalidate_game_officials_list_cache_on_save",
)
post_delete.connect(
    _invalidate_game_officials_list_cache,
    sender=GameOfficial,
    dispatch_uid="officials.invalidate_game_officials_list_cache_on_delete",
)

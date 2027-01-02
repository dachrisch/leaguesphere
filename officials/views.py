import json
import logging
from datetime import date, datetime, timedelta

from django.contrib import messages
from django.core.cache import cache
from django.http import Http404, HttpResponse, HttpResponsePermanentRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.html import format_html, format_html_join
from django.utils.translation import gettext as _
from django.views import View
from django.views.decorators.cache import cache_page
from requests import RequestException

from gamedays.models import Association, Team, Gameinfo, GameOfficial
from core.serializer_utils import Obfuscator
from core.authz import decide
from core.serializer_utils import reveals_official_names
from django.utils.functional import SimpleLazyObject
from gamedays.permissions import authz_actor
from officials.api.serializers import (
    OfficialSerializer,
    OfficialGamelistSerializer,
)
from officials.constants import OFFICIALS_STATISTICS_FOR_SEASON
from officials.forms import (
    AddExternalGameOfficialEntryForm,
    AddInternalGameOfficialEntryForm,
)
from officials.list_cache import (  # noqa: F401 -- re-exported
    GAME_OFFICIALS_LIST_CACHE_VERSION,
    _game_officials_list_cache_prefix,
    invalidate_game_officials_list_cache,
)
from officials.models import Official
from officials.service.association_resolution import UnknownAssociationError
from officials.service.association_summary import summarize_association
from officials.service.association_officials import (
    association_legacy_check,
    association_reveal_flags,
    build_official_groups,
    group_by_of,
    license_filter_of,
    scoped_officials,
)
from officials.service.course_signups import (
    add_course_signups,
    add_team_ids,
    last_course_sync,
)
from officials.service.boff_license_calculation import LicenseStrategy
from officials.service.moodle.moodle_service import MoodleService
from officials.service.official_service import OfficialService
from officials.service.officials_repository_service import OfficialsRepositoryService
from officials.identity import (
    moodle_official_id,
)
from officials.selfservice import (
    acting_official_id,
    can_edit_official,
    delete_remember_cookie,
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
        # no staff exclusion. The section is *not* rendered on the initial
        # page load: it is filled in by a lazy fragment request
        # (OfficialsTeamOfficiatedGamesView) so the page's TTFB stays flat
        # regardless of how many gamedays the team officiated.
        context["show_officiated_games"] = (
            request.user.is_authenticated and acting_official_id(request) is None
        )
        context["officiated_games"] = []
        if context["show_officiated_games"]:
            context["officiated_games_url"] = reverse(
                "view-officials-officiated-games",
                kwargs={"pk": team_id, "season": year},
            )

        return render(
            request,
            self.template_name,
            context,
        )


class OfficialsTeamOfficiatedGamesView(View):
    """HTML fragment with a team's officiated games.

    Public read (D3): returns the lazy-loaded officiated-games table for
    signed-in users; empty for anonymous visitors.
    Loaded lazily by ``OfficialsTeamListView``'s template so the initial
    page load stays flat (~<1s TTFB) for signed-in users independent of the
    number of officiated gamedays. The (pandas-heavy) per-gameday query
    work only runs here, on demand.
    """

    public_read = True
    template_name = "officials/_officiated_games_fragment.html"

    def get(self, request, **kwargs):
        team_id = kwargs.get("pk")
        year = kwargs.get("season", datetime.today().year)
        show = request.user.is_authenticated and acting_official_id(request) is None
        if not show:
            return HttpResponse("")
        from officials.service.officiated_games import team_officiated_games

        games = team_officiated_games(
            team_id,
            year,
            include_official_actions=is_officials_staff(request),
            next_path=reverse(
                "view-officials-list-for-team-and-year",
                kwargs={"pk": team_id, "season": year},
            ),
        )
        return render(
            request,
            self.template_name,
            {"officiated_games": games},
        )


# The duty list lives in its own module; re-exported so ``officials/urls.py``
# and callers stay unchanged.
from .duty_views import (  # noqa: E402,F401
    GAME_OFFICIALS_LIST_CACHE_SECONDS,
    GameOfficialListView,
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
        from officials.urls import OFFICIALS_LIST_FOR_ALL_TEAMS

        try:
            result = MoodleService().update_licenses(course_ids, ignore_year)
        except RequestException as error:
            # Not configured (MissingSchema) or unreachable. Only the kind is
            # logged: the message carries the token in its URL.
            logger.warning("Moodle report failed: %s", type(error).__name__)
            messages.error(request, _("officials.license_check.moodle_unavailable"))
            return redirect(OFFICIALS_LIST_FOR_ALL_TEAMS)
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
            viewer=authz_actor(request),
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
    """An association's officials list v2 at ``/association/<slug>/officials/``.

    Public read (D3): the registered ∪ deployed union, grouped by league, club
    or flat, with the valid-licence-only default and the wider filters. Names
    and contact data follow the association-bound ``officials.manage`` /
    ``officials.read_unmasked`` grants (plus the legacy staff/account rule);
    league-only actors see their own leagues' teams.
    """

    public_read = True
    template_name = "officials/association_list.html"

    def get(self, request, *args, **kwargs):
        association = get_object_or_404(
            Association.objects.exclude(abbr="OHNE"), slug=kwargs["slug"]
        )
        today = date.today()
        year = today.year
        license_filter = license_filter_of(request.GET.get("license"))
        group_by = group_by_of(request.GET.get("group"))
        reveals, reveals_contact = association_reveal_flags(request, association)
        actor = authz_actor(request)
        officials = list(
            scoped_officials(
                association, year, actor=actor, license_filter=license_filter
            )
        )
        rows = OfficialSerializer(
            instance=officials,
            is_staff=reveals,
            fetch_email=reveals_contact,
            many=True,
        ).data
        add_team_ids(rows, officials)
        context = {
            "association": association,
            "reveals": reveals,
            "reveals_contact": reveals_contact,
            "result": rows,
            "season": year,
            "license_filter": license_filter,
            "group_by": group_by,
            "groups": build_official_groups(officials, rows, year, group_by),
            "group_options": [
                {
                    "key": key,
                    "label": label,
                    "active": key == group_by,
                }
                for key, label in (
                    ("league", _("officials.association.group_league")),
                    ("club", _("officials.association.group_club")),
                    ("flat", _("officials.association.group_flat")),
                )
            ],
            "license_options": [
                {
                    "key": key,
                    "label": label,
                    "active": key == license_filter,
                }
                for key, label in (
                    ("valid", _("officials.association.license_valid")),
                    ("all", _("officials.association.license_all")),
                    ("unlicensed", _("officials.association.license_unlicensed")),
                )
            ],
        }
        if reveals_contact:
            add_course_signups(rows, officials, today)
            context["last_course_sync"] = last_course_sync(today)
        context["summary"] = summarize_association(rows, with_signups=reveals_contact)
        return render(request, self.template_name, context)


class LegacyAssociationOfficialsRedirectView(View):
    """Public 301 redirect from ``/officials/<abbr>/list/`` to the association URL."""

    public_read = True
    target_name = "association-officials"

    def get(self, request, abbr, *args, **kwargs):
        association = get_object_or_404(Association, abbr=abbr)
        url = reverse(self.target_name, kwargs={"slug": association.slug})
        query = request.META.get("QUERY_STRING", "")
        if query:
            url = f"{url}?{query}"
        return HttpResponsePermanentRedirect(url)


class LegacyAssociationOfficialsCsvRedirectView(LegacyAssociationOfficialsRedirectView):
    """Public 301 redirect from the old abbreviation CSV URL to the slug CSV."""

    target_name = "association-officials-csv"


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

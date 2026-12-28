import logging
from copy import copy
from functools import partial

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Max
from django.shortcuts import render, get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.functional import SimpleLazyObject, cached_property
from django.utils.translation import gettext as _
from django.views import View
from django.views.generic import (
    DetailView,
    UpdateView,
    CreateView,
    FormView,
    DeleteView,
    TemplateView,
)
from formtools.wizard.views import SessionWizardView

from core.authz import REFUSED_DETAIL, decide
from core.authz.views import CanRequiredMixin, actor_for

from gameevents.service.projector import InvalidEnvelope
from gamedays.service import detail_context, gameday_swiss
from gamedays.service.gameday_publish_service import has_canvas
from gamedays.service.sports_event_ld import build_sports_event_ld
from .constants import (
    LEAGUE_GAMEDAY_DETAIL,
    LEAGUE_GAMEDAY_LIST_AND_YEAR,
    LEAGUE_GAMEDAY_LIST,
    LEAGUE_GAMEDAY_GAMEINFOS_WIZARD,
    LEAGUE_GAMEDAY_GAMEINFOS_UPDATE,
    LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE,
    LEAGUE_GAMEDAY_LEAGUE_STATISTICS,
    LEAGUE_TOURNAMENT_DETAIL,
    LEAGUE_SEASON_CREATE,
    LEAGUE_SEASON_UPDATE,
    LEAGUE_SEASON_LEAGUE_COPY,
    LEAGUE_SEASON_LEAGUE_ASSIGN,
)
from .forms import (
    GamedayForm,
    GamedayGaminfoFieldsAndGroupsForm,
    GameinfoForm,
    get_gameinfo_formset,
    schedule_group_choices,
    schedule_team_names,
    GamedayFormatForm,
    GamedayFormContext,
    SCHEDULE_MAP,
    SCHEDULE_CUSTOM_CHOICE_C,
    ResourceUrlFormSet,
)
from .models import (
    Gameday,
    Gameinfo,
    League,
    ResourceUrl,
    Tournament,
)
from .notice_views import GamedayNoticeFormMixin
from .service.gameday_form_service import GamedayFormService
from .service.gameday_list import (
    PAST,
    UPCOMING,
    ListRequest,
    build_gameday_list,
    default_view,
    list_url,
)
from .service.gameday_service import GamedayService, GamedayGameService
from .service.gameday_service import EventsTableError, statistic_html
from .permissions import (
    audited_write,
    authz_actor,
    is_staff_or_author,
    target_league_allowed,
)
from .service.draft_visibility import hide_drafts
from core.authz.menu import menu_can
from .service.detail_permissions import (
    detail_permissions,
    may_delete_gameday,
    panel_permissions,
)
from .service.league_dashboard import build_dashboard
from .service.league_season import league_names, season_years
from .service.league_statistics import (
    compute_league_statistics,
    top_players,
    top_teams,
)
from .service.league_statistics_page import player_tabs
from .service.schedule_rows import status_label
from .service.tournament_service import TournamentService
from .wizard import (
    FIELD_GROUP_STEP,
    GAMEDAY_FORMAT_STEP,
    GAMEINFO_STEP,
    WizardStepHandler,
    WIZARD_STEP_HANDLER_MAP,
)

logger = logging.getLogger(__name__)


class StaffGamedayPageMixin(LoginRequiredMixin, CanRequiredMixin):
    """A gameday staff page (R3-2): ``is_staff`` decides until ``gamedays`` is on.

    Anonymous users are sent to the login first, as before. The URL's gameday
    (``pk``) is the object of ``gameday.edit`` and names the league whose
    switch applies; it is loaded lazily, so with ``gamedays`` *off* everywhere
    it is never read (a missing one is still the view's own 404). Once the
    area is *on*, the league admin and the gameday's author (D36) pass.
    """

    can_action = "gameday.edit"

    def get_can_object(self):
        pk = self.kwargs.get("pk")
        return SimpleLazyObject(lambda: Gameday.objects.filter(pk=pk).first())

    def legacy_check(self) -> bool:
        return self.request.user.is_staff


def _can_manage_seasons(request) -> bool:
    """R6-3: the season/league setup link is ``league.configure``.

    Staff only while the gamedays area is off; once it is on, a league admin
    without ``is_staff`` gets the link too.
    """
    return menu_can(request, "league.configure", legacy=lambda: request.user.is_staff)


def _can_create_gameday(request) -> bool:
    """The rule of the menu's create entry (R6-3)."""
    return menu_can(request, "gameday.create", legacy=lambda: request.user.is_staff)


def _ranked_teams(teams, attr: str, ascending: bool = False) -> list:
    """The top three teams with their competition rank, as the player lists."""
    top = top_teams(teams, attr, 3, ascending)
    values = [getattr(team, attr) for team in top]
    return [(values.index(value) + 1, team) for value, team in zip(values, top)]


def _league_filter_options(year: int, actor, selected: str) -> list[str]:
    """The year's league names, keeping ``selected`` even without gamedays.

    Like the season drop-down, which re-adds the selected year, an older-year
    page of a league with no gamedays in that year must still show (and mark)
    the league the URL selected.
    """
    leagues = list(league_names(year, actor))
    if selected not in leagues:
        leagues.append(selected)
        leagues.sort()
    return leagues


def _leaderboards(statistics) -> dict:
    """The dashboard's statistics lists, three rows each."""
    # Deliberate asymmetry: a team without an interception is no "most
    # interceptions" candidate, but a team that allowed none stays in "fewest
    # points allowed" (0 is the best value there).
    intercepting = [team for team in statistics.teams if team.interceptions > 0]
    lists = {
        "top_scoring_teams": _ranked_teams(statistics.teams, "points_per_game"),
        "top_intercepting_teams": _ranked_teams(intercepting, "interceptions_per_game"),
        "fewest_allowed_teams": _ranked_teams(
            statistics.teams, "allowed_per_game", ascending=True
        ),
        # ``top_players`` keeps every tie of rank 3; the tiles stay at three.
        "top_scorers": top_players(statistics.players, "points", 3)[:3],
        "top_interceptors": top_players(statistics.players, "interceptions", 3)[:3],
    }
    return {**lists, "has_statistics": any(lists.values())}


class GamedayListView(View):
    model = Gameday
    template_name = "gamedays/gameday_list.html"

    def get(self, request, *args, **kwargs):
        today = timezone.localdate()
        year = kwargs.get("season", today.year)
        show_all_games = request.GET.get("showAllGames") == "true"
        if "league" in kwargs:
            return self._dashboard(request, year, kwargs["league"], show_all_games)
        asked = ListRequest(
            season=kwargs.get("season"),
            view=request.GET.get("view", ""),
            show_all=show_all_games,
            page=request.GET.get("page", "1"),
        )
        listed = build_gameday_list(authz_actor(request), today, asked)
        path = reverse(
            (
                LEAGUE_GAMEDAY_LIST
                if asked.season is None
                else LEAGUE_GAMEDAY_LIST_AND_YEAR
            ),
            kwargs=kwargs,
        )
        url = partial(list_url, path, default_view(asked.season, today))
        # Links inside an embed stay in the embed.
        link = partial(url, is_extern=bool(request.GET.get("isExtern")))
        shown = listed.shown
        return render(
            request,
            self.template_name,
            {
                "list": listed,
                "shown": shown,
                "today": today,
                "gamedays": shown.gamedays,
                "seasons": listed.seasons,
                "selected_season": listed.season,
                "leagues": listed.leagues,
                "list_is_season_bound": asked.season is not None,
                "upcoming_url": link(UPCOMING),
                "past_url": link(PAST),
                "previous_url": link(listed.view, shown.page - 1),
                "next_url": link(listed.view, shown.page + 1),
                "canonical_url": request.build_absolute_uri(
                    url(listed.view, shown.page)
                ),
                "can_create_gameday": _can_create_gameday(request),
                "can_manage_seasons": _can_manage_seasons(request),
                "season_year_pattern": LEAGUE_GAMEDAY_LIST_AND_YEAR,
                "league_year_url_pattern": LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE,
            },
        )

    def _dashboard(self, request, year: int, league: str, show_all: bool):
        actor = authz_actor(request)
        dashboard = build_dashboard(league, year, actor)
        # Early in a year a league has nothing to show yet: land on the latest
        # year that has gamedays instead of an empty page.
        is_current = year == timezone.localdate().year
        if is_current and not dashboard.gameday_count and dashboard.years:
            url = reverse(
                LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE,
                kwargs={"season": dashboard.years[0], "league": league},
            )
            # Only what this page reads is carried over, as a constant: the
            # visitor's query string never reaches the redirect target.
            if show_all:
                url += "?showAllGames=true"
            return redirect(url)
        statistics = compute_league_statistics(league, year, actor)
        return render(
            request,
            "gamedays/league_dashboard.html",
            {
                "dashboard": dashboard,
                "statistics": statistics,
                "show_all": show_all,
                "is_live": any(
                    row.status and row.status["live"] for row in dashboard.today
                ),
                **_leaderboards(statistics),
                "statistics_url": reverse(
                    LEAGUE_GAMEDAY_LEAGUE_STATISTICS,
                    kwargs={"season": year, "league": league},
                ),
                "can_manage_seasons": _can_manage_seasons(request),
                # ``partials/season_select.html``
                "league_name": league,
                "selected_year": year,
                "years": dashboard.years,
                "season_url_name": LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE,
                # ``utils/league_filter.html``
                "leagues": _league_filter_options(year, actor, league),
                "selected_league": league,
                "selected_season": year,
                "league_year_url_pattern": LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE,
            },
        )


class GamedayLeagueStatisticView(TemplateView):
    template_name = "gamedays/statistics/league_statistics.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # ``season`` in the URL is the calendar year, as on the league page.
        year, league = kwargs["season"], kwargs["league"]
        actor = authz_actor(self.request)
        statistics = compute_league_statistics(league, year, actor)
        context.update(
            {
                "league_name": league,
                "selected_year": year,
                "years": season_years(league, actor),
                "player_tabs": player_tabs(statistics),
                "teams": top_teams(
                    statistics.teams, "points_per_game", len(statistics.teams)
                ),
                "show_names": statistics.show_names,
                "season_url_name": LEAGUE_GAMEDAY_LEAGUE_STATISTICS,
                "league_url_name": LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE,
            }
        )
        return context


class GamedayDetailView(DetailView):
    model = Gameday
    template_name = "gamedays/gameday_detail.html"

    def get_queryset(self):
        return hide_drafts(
            Gameday.objects.select_related("league", "season", "author"),
            authz_actor(self.request),
        ).prefetch_related("resourceurl_set")

    def get_context_data(self, **kwargs):
        context = super(GamedayDetailView, self).get_context_data()
        gameday = context["gameday"]
        gs = GamedayService.create(gameday.pk)

        # Only relevant pre-migration, and only for users who could ever see
        # the button -- once a designer_state exists the template shows the
        # "open in Designer" link instead, and anonymous/non-privileged
        # visitors never see the migrate button at all, so skip the extra
        # queries entirely for them. Reuses the real build_plan() logic
        # (rather than a separate lightweight check) so this can never drift
        # from what actually determines success/failure.
        context["can_migrate"] = False
        user = self.request.user
        # The schedule's designer/migrate buttons follow ``gameday.edit`` (R3-2):
        # staff or the author until ``gamedays`` is on, then the league admin
        # too. The anonymous never may, so they cost no decision.
        # with the active league, as the staff pages the buttons open decide
        actor, league = actor_for(self.request)
        user_could_see_button = user.is_authenticated and decide(
            actor,
            "gameday.edit",
            gameday,
            league,
            legacy=lambda: is_staff_or_author(user, gameday),
        )
        context["can_edit_schedule"] = user_could_see_button
        context.update(detail_permissions(self.request, gameday, user))
        if context["show_admin_options"]:
            context.update(panel_permissions(self.request, gameday))
        # only the schedule's own buttons ask: no query for everyone else
        context["has_canvas"] = user_could_see_button and has_canvas(gameday)
        if user_could_see_button and not context["has_canvas"]:
            from gamedays.service.gameday_migration_service import (
                GamedayMigrationError,
                GamedayMigrationService,
            )

            try:
                GamedayMigrationService(gameday).build_plan()
                context["can_migrate"] = True
            except GamedayMigrationError:
                context["can_migrate"] = False

        render_configs = {
            "index": False,
            "classes": ["table", "table-hover"],
            "border": 0,
            "justify": "left",
        }
        draft = detail_context.DetailContextDraft(
            request=self.request,
            gameday=gameday,
            gs=gs,
            context=context,
            render_configs=render_configs,
        )
        draft.qualify_table = gs.get_qualify_table()
        draft.raw_qualify_table = draft.qualify_table
        draft.final_table = gs.get_final_table()
        detail_context.build(draft)

        context["swiss_standings"] = gameday_swiss.swiss_standings_context(gameday, gs)
        context["info"] = {
            "schedule": gs.get_schedule_rows(),
            "qualify_table": draft.qualify_table,
            "final_table": draft.final_table,
            "officials": draft.officials,
            "offense_table": statistic_html(
                gs.get_offense_player_statistics_table(), render_configs
            ),
            "defense_table": statistic_html(
                gs.get_defense_player_statistic_table(), render_configs
            ),
            "external_urls": [
                {"description": url.description, "url": url.url}
                for url in gameday.resourceurl_set.all()
            ],
            "url_pattern_official": draft.url_pattern_official,
            "url_pattern_official_signup": draft.url_pattern_official_signup,
            "url_pattern_liveticker": draft.url_pattern_liveticker,
            "extended_info": draft.config.get("show_player_names", False),
        }
        context["can_delete_schedule"] = (
            context["show_admin_options"]
            and user_could_see_button
            and not context["has_canvas"]
            and bool(context["info"]["schedule"])
        )

        return context


class GamedayCreateView(StaffGamedayPageMixin, CreateView):
    # creating has no gameday yet: ``gameday.create``, which no league switch
    # reaches without an active league
    can_action = "gameday.create"
    form_class = GamedayForm
    template_name = "gamedays/gameday_form.html"
    model = Gameday
    pk = None

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["cancel_url"] = reverse(LEAGUE_GAMEDAY_LIST)
        context["action_label"] = _("gamedays.views.create_gameday_action")

        if "url_formset" not in context:
            if self.request.method == "POST":
                context["url_formset"] = ResourceUrlFormSet(
                    self.request.POST, prefix="urls"
                )
            else:
                context["url_formset"] = ResourceUrlFormSet(prefix="urls")
        return context

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["context"] = GamedayFormContext(
            author=self.request.user, init_format=True
        )
        return kwargs

    def post(self, request, *args, **kwargs):
        self.object = None
        form = self.get_form()
        url_formset = ResourceUrlFormSet(request.POST, prefix="urls")

        if form.is_valid() and url_formset.is_valid():
            return self.form_valid(form, url_formset)
        return self.form_invalid(form, url_formset)

    def get_can_object(self):
        return None

    def form_valid(self, form: GamedayForm, url_formset):
        league = getattr(form.cleaned_data.get("league"), "pk", None)
        if not target_league_allowed(self.request, "gameday.create", league):
            raise PermissionDenied(REFUSED_DETAIL)
        target = League(pk=league) if league is not None else None
        with audited_write(self.request, "gameday.create", league=target) as write:
            self.object = write.obj = form.save()
            url_formset.instance = self.object
            url_formset.save()
        return redirect(self.get_success_url())

    def form_invalid(self, form, url_formset):
        return self.render_to_response(
            self.get_context_data(form=form, url_formset=url_formset)
        )

    def get_success_url(self):
        action_map = {
            "gameinfos_create": LEAGUE_GAMEDAY_GAMEINFOS_WIZARD,
            "gameinfos_update": LEAGUE_GAMEDAY_GAMEINFOS_UPDATE,
        }

        post_action = self.request.POST.get("action")
        kwargs = {"pk": self.object.pk}

        url_name = action_map.get(post_action, LEAGUE_GAMEDAY_DETAIL)
        return reverse(url_name, kwargs=kwargs)


class GamedayUpdateView(StaffGamedayPageMixin, GamedayNoticeFormMixin, UpdateView):
    form_class = GamedayForm
    template_name = "gamedays/gameday_form.html"
    model = Gameday

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        gameday = self.object  # UpdateView already fetched this — no need to re-query
        context["cancel_url"] = reverse(
            LEAGUE_GAMEDAY_DETAIL, kwargs={"pk": gameday.pk}
        )
        context["action_label"] = _("gamedays.views.update_gameday_action")

        if "url_formset" not in context:
            if self.request.method == "POST":
                context["url_formset"] = ResourceUrlFormSet(
                    self.request.POST, instance=gameday, prefix="urls"
                )
            else:
                context["url_formset"] = ResourceUrlFormSet(
                    instance=gameday, prefix="urls"
                )
        return self.notice_context(context)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["context"] = GamedayFormContext(
            # an edit keeps the gameday's author: the editor must not take over
            # the author's own-gameday right (D36)
            author=self.object.author,
        )
        return kwargs

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        form = self.get_form()
        url_formset = ResourceUrlFormSet(
            request.POST, instance=self.object, prefix="urls"
        )
        self.notice_form = self.get_notice_form(request.POST)
        if self.forms_valid(form, url_formset):
            return self.form_valid(form, url_formset)
        return self.form_invalid(form, url_formset)

    def form_valid(self, form, url_formset):
        # the form has already set the new values on the object: the league
        # it is in now comes from the form's initial data
        current = form.initial.get("league")
        league = getattr(form.cleaned_data.get("league"), "pk", current)
        if not target_league_allowed(self.request, "gameday.edit", league, current):
            raise PermissionDenied(REFUSED_DETAIL)
        before = copy(self.object)
        before.league_id = current
        moved_to = League(pk=league) if league != current else None
        with audited_write(
            self.request, "gameday.edit", before, league=moved_to
        ) as write:
            response = super().form_valid(form)  # saves GamedayForm, sets self.object
            url_formset.save()
            self.save_notice_form()
            write.obj = self.object  # a move is recorded in the league it enters
        return response

    def form_invalid(self, form, url_formset):
        return self.render_to_response(
            self.get_context_data(form=form, url_formset=url_formset)
        )

    def get_success_url(self):
        return reverse("league-gameday-detail", kwargs={"pk": self.object.pk})

    # noinspection PyMethodMayBeStatic
    def _format_array(self, data):
        return [value.strip() for value in data.split(",")]


class GamedayGameDetailView(DetailView):
    model = Gameinfo
    template_name = "gamedays/games/game_detail.html"

    def get_queryset(self):
        return hide_drafts(
            Gameinfo.objects.select_related("gameday"),
            authz_actor(self.request),
            "gameday__",
        )

    def get_context_data(self, **kwargs):
        context = super(GamedayGameDetailView, self).get_context_data()
        gameinfo = context["gameinfo"]
        ggs = GamedayGameService(gameinfo.pk)
        render_configs = {
            "index": False,
            "border": 0,
            "justify": "center",
            "table_id": "team_log_events",
        }
        classes = [
            "table",
            "table-hover",
            "table-condensed",
            "table-responsive",
            "text-center",
        ]

        split_score_table, split_score_repaired = ggs.get_split_score_table()

        split_score_table_html = split_score_table.to_html(
            **{**render_configs, "classes": classes + ["game-split-score-table"]}
        )

        if split_score_repaired:
            split_score_table_html = f"""{split_score_table_html}<br>
<small>{_("gamedays.views.split_score_warning")}</small>"""

        events_table = ggs.get_events_table()
        context["info"] = {
            "away_team": ggs.away_team_name,
            "home_team": ggs.home_team_name,
            **ggs.fan_display,  # fan-facing: club name plus category badge
            "date": gameinfo.gameday.date,
            "status": status_label(gameinfo.status),
            "events_table_error": isinstance(events_table, EventsTableError),
            # Every events_table shape has to_html: a DataFrame renders the
            # log, EventsTableError returns its plain-text message.
            "events_table": events_table.to_html(
                **{
                    **render_configs,
                    "classes": classes + ["game-log-table"],
                    # Only this table keeps escape=False: its cells carry <b>
                    # and <s> markup, GamedayGameService escapes all the rest.
                    "escape": False,
                }
            ),
            "split_score_table": split_score_table_html,
            "game_setup_details": {},
        }
        context["sports_event_ld"] = self._build_sports_event_ld(
            gameinfo, context["info"]
        )
        return context

    def _build_sports_event_ld(self, gameinfo: Gameinfo, info: dict) -> str:
        return build_sports_event_ld(self.request, gameinfo, info)


class GameinfoWizard(StaffGamedayPageMixin, SessionWizardView):
    form_list = [
        (FIELD_GROUP_STEP, GamedayGaminfoFieldsAndGroupsForm),
        (GAMEDAY_FORMAT_STEP, GamedayFormatForm),
        (GAMEINFO_STEP, GameinfoForm),
    ]

    TEMPLATES = {
        GAMEDAY_FORMAT_STEP: "gamedays/wizard_form/gamedays_format.html",
        FIELD_GROUP_STEP: "gamedays/wizard_form/fields_groups.html",
        GAMEINFO_STEP: "gamedays/wizard_form/gameinfos.html",
    }

    def get_template_names(self):
        return [self.TEMPLATES[self.steps.current]]

    @property
    def wizard_state(self):
        """Lazily create and return persistent extra data in wizard storage."""
        self.storage.extra_data = getattr(self.storage, "extra_data", {})
        return self.storage.extra_data

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["cancel_url"] = reverse(
            LEAGUE_GAMEDAY_DETAIL, kwargs={"pk": self.gameday.pk}
        )
        context["action_label"] = _("gamedays.views.create_schedule_action")
        if self.steps.current == GAMEDAY_FORMAT_STEP:
            field_group_step = self.wizard_state.get(FIELD_GROUP_STEP) or {}
            schedule_format = field_group_step.get(
                GamedayGaminfoFieldsAndGroupsForm.FORMAT_C
            )
            schedule_name = SCHEDULE_MAP.get(schedule_format, {}).get(
                "name", _("gamedays.views.schedule_name_missing")
            )
            context["action_label"] = _(
                "gamedays.views.create_schedule_action_with_name"
            ) % {"name": schedule_name}
            context["schedule_name"] = schedule_name
        return context

    def get_form_list(self):
        form_list = super().get_form_list()

        field_group_step = self.wizard_state.get(FIELD_GROUP_STEP, {})
        format_value = field_group_step.get(GamedayGaminfoFieldsAndGroupsForm.FORMAT_C)

        if format_value == SCHEDULE_CUSTOM_CHOICE_C:
            form_list = {
                key: val for key, val in form_list.items() if key != GAMEDAY_FORMAT_STEP
            }
        else:
            form_list = {
                key: val for key, val in form_list.items() if key != GAMEINFO_STEP
            }

        return form_list

    def get_form(self, step=None, data=None, files=None):
        step = step or self.steps.current
        form = super().get_form(step, data, files)
        handler: WizardStepHandler = WIZARD_STEP_HANDLER_MAP.get(step)
        if handler:
            form = handler.handle_form(self, form, data)

        return form

    @cached_property
    def gameday(self):
        return get_object_or_404(Gameday, pk=self.kwargs["pk"])

    def process_step(self, form):
        handler: WizardStepHandler = WIZARD_STEP_HANDLER_MAP.get(self.steps.current)
        if handler:  # pragma: no branch -- every wizard step has a handler
            with audited_write(self.request, "gameday.edit", self.gameday):
                handler.handle_process_step(self, form)

        return super().process_step(form)

    def done(self, form_list, **kwargs):
        gameday_id = self.gameday.pk
        field_group_step = self.wizard_state.get(FIELD_GROUP_STEP, {})
        format_value = field_group_step.get(GamedayGaminfoFieldsAndGroupsForm.FORMAT_C)

        if format_value != SCHEDULE_CUSTOM_CHOICE_C:
            return redirect(
                reverse(LEAGUE_GAMEDAY_GAMEINFOS_UPDATE, kwargs={"pk": gameday_id})
            )
        return redirect(reverse(LEAGUE_GAMEDAY_DETAIL, kwargs={"pk": gameday_id}))


class GameinfoUpdateView(StaffGamedayPageMixin, FormView):
    form_class = None
    template_name = "gamedays/wizard_form/gameinfos.html"

    def get_form_class(self):
        return get_gameinfo_formset(extra=0)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        gameday = Gameday.objects.get(pk=self.kwargs["pk"])
        context["cancel_url"] = reverse(
            LEAGUE_GAMEDAY_DETAIL, kwargs={"pk": gameday.pk}
        )
        context["action_label"] = _("gamedays.views.update_schedule_action")
        return context

    def get(self, request, *args, **kwargs):
        gameday = get_object_or_404(Gameday, pk=self.kwargs["pk"])
        qs = Gameinfo.objects.filter(gameday=gameday)

        if not qs.exists():
            return redirect(
                reverse(LEAGUE_GAMEDAY_GAMEINFOS_WIZARD, kwargs={"pk": gameday.pk})
            )

        return super().get(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        if request.POST.get("wizard_goto_step") == "reset_gameinfos":
            return redirect(
                reverse(
                    LEAGUE_GAMEDAY_GAMEINFOS_WIZARD, kwargs={"pk": self.kwargs["pk"]}
                )
            )
        return super().post(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        gameday = get_object_or_404(Gameday, pk=self.kwargs["pk"])
        qs = (
            Gameinfo.objects.filter(gameday=gameday)
            .select_related("officials", "league_group")
            .prefetch_related("gameresult_set__team")
        )
        number_fields = qs.aggregate(Max("field"))["field__max"] or 1

        field_choices = [
            (f"{n}", _("gamedays.views.field_choice") % {"number": n})
            for n in range(1, number_fields + 1)
        ]

        kwargs.update(
            {
                "queryset": qs,
                "prefix": GAMEINFO_STEP,
                "form_kwargs": {
                    "group_choices": schedule_group_choices(qs),
                    "field_choices": field_choices,
                    "teams": schedule_team_names(qs),
                },
            }
        )
        return kwargs

    def form_valid(self, formset):
        gameday = get_object_or_404(Gameday, pk=self.kwargs["pk"])
        try:
            # all games or none, also while no audit opens a transaction
            with (
                audited_write(self.request, "gameday.edit", gameday),
                transaction.atomic(),
            ):
                GamedayFormService(gameday).update_schedule(
                    formset, author=self.request.user
                )
        except InvalidEnvelope:
            logger.exception(
                "Schedule edit of gameday %s could not be recorded in the event log",
                gameday.pk,
            )
            messages.error(self.request, _("gamedays.results.event_log_failed"))
            return redirect(LEAGUE_GAMEDAY_GAMEINFOS_UPDATE, pk=gameday.pk)

        return redirect(reverse(LEAGUE_GAMEDAY_DETAIL, kwargs={"pk": gameday.pk}))


class StaffDeleteView(StaffGamedayPageMixin, DeleteView):
    """
    Generic delete view for a gameday's staff pages, without a template.
    Subclasses must define:
        - model
    """

    template_name = None

    def get(self, request, *args, **kwargs):
        # The confirmation is a dialog on the gameday page. A GET arrives here
        # after a login in between: go back to the page that asks.
        return redirect(LEAGUE_GAMEDAY_DETAIL, pk=self.kwargs["pk"])

    def form_valid(self, form):
        # a copy: the delete clears the object's pk before the audit reads it
        with audited_write(self.request, "gameday.edit", copy(self.object)):
            return super().form_valid(form)


class GamedayDeleteView(StaffDeleteView):
    """Delete a gameday. Like the API, a published gameday is not the author's
    to delete (D36 covers drafts): once ``gamedays`` is on, deleting one also
    needs ``league.configure`` there (its league admin, a system admin)."""

    model = Gameday

    def form_valid(self, form):
        if not may_delete_gameday(self.request, self.object):
            raise PermissionDenied(REFUSED_DETAIL)
        return super().form_valid(form)

    def get_success_url(self):
        from django.contrib import messages

        messages.success(self.request, _("gamedays.views.gameday_deleted"))

        return reverse(LEAGUE_GAMEDAY_LIST)


class GameinfoDeleteView(StaffDeleteView):
    model = Gameday

    def form_valid(self, form):
        gameday: Gameday = self.get_object()

        with audited_write(self.request, "gameday.edit", gameday):
            Gameinfo.objects.filter(gameday=gameday).delete()

        from django.contrib import messages

        messages.success(
            self.request,
            _("gamedays.views.schedule_deleted"),
        )

        return redirect(LEAGUE_GAMEDAY_DETAIL, pk=gameday.pk)


class TournamentDetailView(DetailView):
    model = Tournament
    template_name = "gamedays/tournament_detail.html"

    def get_queryset(self):
        return Tournament.objects.prefetch_related(
            "rows__columns__column_games__gameinfo__gameday__league",
            "rows__columns__column_games__gameinfo__gameresult_set__team",
            "resourceurl_set",
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["info"] = TournamentService.build_context(self.object)
        return context


# Phase 3 Layer 2: the season-rollover orchestration lives in its own module;
# re-exported here so ``gamedays/urls.py`` and existing importers stay unchanged.
from .season_rollover_views import (  # noqa: F401
    GamedayCreateChooserView,
    StaffOnlyMixin,
    SeasonListView,
    SeasonCreateView,
    SeasonUpdateView,
    SeasonLeagueTeamSetupView,
    SeasonLeagueTeamCopyView,
    SeasonLeagueTeamAssignView,
)

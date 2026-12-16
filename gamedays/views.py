import json
from copy import copy
from datetime import datetime, timedelta

import pandas as pd
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Max
from django.db.models.functions import ExtractYear
from django.shortcuts import render, get_object_or_404, redirect
from django.templatetags.static import static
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

from gamedays.service import detail_context, league_table_hooks, liveticker_hooks
from .constants import (
    LEAGUE_GAMEDAY_DETAIL,
    LEAGUE_GAMEDAY_LIST_AND_YEAR,
    LEAGUE_GAMEDAY_LIST,
    LEAGUE_GAMEDAY_GAMEINFOS_WIZARD,
    LEAGUE_GAMEDAY_GAMEINFOS_UPDATE,
    LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE,
    LEAGUE_GAMEDAY_LEAGUE_STATISTICS,
    LEAGUE_TOURNAMENT_DETAIL,
    LEAGUE_GAMEDAY_GAME_DETAIL,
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
    GamedayFormatForm,
    GamedayFormContext,
    SCHEDULE_MAP,
    SCHEDULE_CUSTOM_CHOICE_C,
    ResourceUrlFormSet,
)
from .models import (
    Gameday,
    Gameinfo,
    Gameresult,
    League,
    ResourceUrl,
    Tournament,
)
from .notice_views import GamedayNoticeFormMixin
from .service.gameday_form_service import GamedayFormService
from .service.gameday_service import GamedayService, GamedayGameService, EmptySchedule
from .permissions import (
    audited_write,
    authz_actor,
    is_staff_or_author,
    target_league_allowed,
)
from .service.draft_visibility import hide_drafts
from core.authz.menu import menu_can
from .service.detail_permissions import detail_permissions
from .service.gameday_settings import ID
from .service.league_statistics_service import LeagueStatisticsService
from .service.tournament_service import TournamentService
from .wizard import (
    FIELD_GROUP_STEP,
    GAMEDAY_FORMAT_STEP,
    GAMEINFO_STEP,
    WizardStepHandler,
    WIZARD_STEP_HANDLER_MAP,
)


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


class GamedayListView(View):
    model = Gameday
    template_name = "gamedays/gameday_list.html"

    def get(self, request, *args, **kwargs):
        year = kwargs.get("season", timezone.localdate().year)
        show_all_games = request.GET.get("showAllGames") == "true"
        league = kwargs.get("league")
        gamedays = (
            hide_drafts(Gameday.objects.select_related("league"), authz_actor(request))
            .filter(date__year=year)
            .order_by("date", "name")
        )
        leagues = (
            gamedays.values_list("league__name", flat=True)
            .distinct()
            .order_by("league__name")
        )
        # Include today's gamedays (date__gte instead of date__gt)
        filtered_gamedays_by_today = gamedays.filter(
            date__gte=timezone.localdate()
        ).order_by("date", "name")
        if filtered_gamedays_by_today.count() > 0 and not show_all_games:
            gamedays = filtered_gamedays_by_today
        gamedays_filtered_by_league = (
            gamedays.filter(league__name=league) if league else gamedays
        )
        # One shared query (cached for 30 s) covers every row: a gameday with a
        # ticker status today must never cost a query of its own.
        today_status_by_gameday = liveticker_hooks.today_statuses()
        gameday_rows = list(gamedays_filtered_by_league)
        for gameday in gameday_rows:
            gameday.today_status = today_status_by_gameday.get(gameday.pk)
        return render(
            request,
            self.template_name,
            {
                "gamedays": gameday_rows,
                "seasons": hide_drafts(Gameday.objects.all(), authz_actor(request))
                .annotate(year=ExtractYear("date"))
                .values_list("year", flat=True)
                .distinct()
                .order_by("-year"),
                "selected_season": year,
                "leagues": leagues,
                "selected_league": league,
                # R6-3: the season/league setup link is ``league.configure``
                # (staff while the gamedays area is off), so a league admin
                # without ``is_staff`` gets it once the area is on.
                "can_manage_seasons": menu_can(
                    request,
                    "league.configure",
                    legacy=lambda: request.user.is_staff,
                ),
                "season_year_pattern": LEAGUE_GAMEDAY_LIST_AND_YEAR,
                "league_year_url_pattern": LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE,
                "season_year_league_statistic_pattern": LEAGUE_GAMEDAY_LEAGUE_STATISTICS,
            },
        )


class GamedayLeagueStatisticView(TemplateView):
    model = Gameday
    template_name = "gamedays/statistics/league_statistics.html"

    def get_context_data(self, **kwargs):
        context = super(GamedayLeagueStatisticView, self).get_context_data()
        context["season_year_league_pattern"] = LEAGUE_GAMEDAY_LIST_AND_YEAR_AND_LEAGUE
        context = {**context, **kwargs}

        season_config = league_table_hooks.season_config(
            self.kwargs["league"], self.kwargs["season"]
        )
        config = (
            league_table_hooks.season_statistic_settings(season_config)
            if season_config
            else dict()
        )

        render_configs = {
            "index": False,
            "classes": [
                "table",
                "table-hover",
                "table-condensed",
                "table-responsive",
                "text-center",
            ],
            "border": 0,
            "justify": "center",
        }

        lss = LeagueStatisticsService.create(
            **kwargs, top_n_players=league_table_hooks.top_n_player(config)
        )

        td_table = lss.get_touchdowns_table()
        int_table = lss.get_interception_table()
        one_xp_table = lss.get_one_extra_point_table()
        two_xp_table = lss.get_two_extra_point_table()
        safety_table = lss.get_safety_table()
        scoring_players_table = lss.get_top_scoring_players()
        team_statistics_table = lss.get_team_event_summary_table()

        context["info"] = {
            "player_touchdown_table": td_table.to_html(**render_configs),
            "player_interception_table": int_table.to_html(**render_configs),
            "player_one_extra_point_table": one_xp_table.to_html(**render_configs),
            "player_two_extra_point_table": two_xp_table.to_html(**render_configs),
            "player_safety_table": safety_table.to_html(**render_configs),
            "player_scoring_table": scoring_players_table.to_html(**render_configs),
            "team_statistics_table": team_statistics_table.to_html(**render_configs),
            "extended_info": config.get("show_player_names", False),
        }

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
        if user_could_see_button and not hasattr(gameday, "designer_state"):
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
            "classes": [
                "table",
                "table-hover",
                "table-condensed",
                "table-responsive",
                "text-center",
            ],
            "border": 0,
            "justify": "left",
            "table_id": "schedule",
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

        schedule = gs.get_schedule()
        if not self.request.user.is_staff:
            if not isinstance(schedule, EmptySchedule):
                del schedule[ID]

        context["info"] = {
            # Only this table keeps escape=False: get_schedule() wraps the
            # officials column in <i> markup and hand-escapes the rest.
            "schedule": schedule.to_html(**{**render_configs, "escape": False}),
            "qualify_table": draft.qualify_table,
            "final_table": draft.final_table,
            "officials": draft.officials,
            "offense_table": gs.get_offense_player_statistics_table().to_html(
                **render_configs
            ),
            "defense_table": gs.get_defense_player_statistic_table().to_html(
                **render_configs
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
        if "notice_form" not in context:
            context["notice_form"] = self.get_notice_form()
        return context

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
        notice_form = self.get_notice_form(request.POST)

        if (
            form.is_valid()
            and url_formset.is_valid()
            and self.notice_form_is_valid(notice_form)
        ):
            return self.form_valid(form, url_formset, notice_form)
        return self.form_invalid(form, url_formset, notice_form)

    def form_valid(self, form, url_formset, notice_form):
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
            self.save_notice_form(notice_form)
            write.obj = self.object  # a move is recorded in the league it enters
        return response

    def form_invalid(self, form, url_formset, notice_form):
        return self.render_to_response(
            self.get_context_data(
                form=form, url_formset=url_formset, notice_form=notice_form
            )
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

        game_setup_details = {}

        if split_score_repaired:
            split_score_table_html = f"""{split_score_table_html}<br>
<small>{_("gamedays.views.split_score_warning")}</small>"""

        events_table = ggs.get_events_table()
        context["info"] = {
            "away_team": ggs.away_team_name,
            "home_team": ggs.home_team_name,
            "date": gameinfo.gameday.date,
            "events_table": (
                events_table.to_html(
                    **{
                        **render_configs,
                        "classes": classes + ["game-log-table"],
                    }
                )
                if isinstance(events_table, pd.DataFrame)
                else events_table.to_html()  # EventsTableError.to_html() returns plain text
            ),
            "split_score_table": split_score_table_html,
            "game_setup_details": game_setup_details,
        }
        context["sports_event_ld"] = self._build_sports_event_ld(
            gameinfo, context["info"]
        )
        return context

    # Games have no stored duration; used to derive an estimated endDate for
    # the JSON-LD payload (matches ScheduleManager.DEFAULT_GAME_LENGTH).
    DEFAULT_EVENT_DURATION_MINUTES = 70

    def _build_sports_event_ld(self, gameinfo: Gameinfo, info: dict) -> str:
        """SportsEvent JSON-LD so AI agents (and Google's Events rich result) can
        cite location, teams, status and score."""
        gameday = gameinfo.gameday
        event_status = (
            "https://schema.org/EventPassed"
            if gameinfo.status == Gameinfo.STATUS_COMPLETED
            else "https://schema.org/EventScheduled"
        )
        scores = {}
        for result in Gameresult.objects.filter(gameinfo=gameinfo).select_related(
            "team"
        ):
            if result.team is None:
                continue
            side = "homeTeam" if result.isHome else "awayTeam"
            scores[side] = {
                "@type": "SportsTeam",
                "name": result.team.description,
                "score": (result.fh or 0) + (result.sh or 0),
            }

        start = datetime.combine(gameday.date, gameinfo.scheduled)
        end = start + timedelta(minutes=self.DEFAULT_EVENT_DURATION_MINUTES)
        game_url = self.request.build_absolute_uri(
            reverse(
                LEAGUE_GAMEDAY_GAME_DETAIL,
                kwargs={"gameday_pk": gameday.pk, "pk": gameinfo.pk},
            )
        )

        payload = {
            "@context": "https://schema.org",
            "@type": "SportsEvent",
            "name": f"{info['home_team']} vs. {info['away_team']}",
            "description": _("gamedays.views.sports_event_description")
            % {
                "home": info["home_team"],
                "away": info["away_team"],
                "league": gameday.league.name,
                "date": gameday.date.strftime("%d.%m.%Y"),
            },
            "sport": "American Flag Football",
            "eventStatus": event_status,
            "startDate": f"{start.date().isoformat()}T{start.strftime('%H:%M')}:00Z",
            "endDate": f"{end.date().isoformat()}T{end.strftime('%H:%M')}:00Z",
            "organizer": {
                "@type": "Organization",
                "name": gameday.league.name,
            },
            "offers": {
                "@type": "Offer",
                "url": game_url,
                "price": "0",
                "priceCurrency": "EUR",
                "availability": "https://schema.org/InStock",
            },
            "image": self.request.build_absolute_uri(
                static("teammanager/icons/football-og.jpg")
            ),
            "speakable": {
                "@type": "SpeakableSpecification",
                "cssSelector": ["h1"],
            },
        }
        if gameday.address:
            payload["location"] = {
                "@type": "Place",
                "name": gameday.name,
                "address": gameday.address,
            }
        payload.update(
            {
                side: team
                for side, team in scores.items()
                if side in ("homeTeam", "awayTeam")
            }
        )
        payload["performer"] = [
            {"@type": "SportsTeam", "name": team["name"]} for team in scores.values()
        ]
        # Embedded raw in a <script> tag, so a name containing "</script>"
        # would close it early. Escape what json_script() escapes.
        return json.dumps(payload).translate(
            {ord("<"): "\\u003C", ord(">"): "\\u003E", ord("&"): "\\u0026"}
        )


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
        qs = Gameinfo.objects.filter(gameday=gameday)

        group_choices = {
            (
                (g.league_group.id, g.league_group.name)
                if g.league_group
                else (g.standing, g.standing)
            )
            for g in qs
            if g.league_group or g.standing
        }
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
                    "group_choices": group_choices,
                    "field_choices": field_choices,
                },
            }
        )
        return kwargs

    def form_valid(self, formset):
        gameday = get_object_or_404(Gameday, pk=self.kwargs["pk"])
        gameday_form_service = GamedayFormService(gameday)

        with audited_write(self.request, "gameday.edit", gameday):
            for current_form in formset:
                if current_form.has_changed():
                    gameday_form_service.handle_gameinfo_and_gameresult(
                        current_form.cleaned_data, current_form.instance
                    )

        return redirect(reverse(LEAGUE_GAMEDAY_DETAIL, kwargs={"pk": gameday.pk}))


class StaffDeleteView(StaffGamedayPageMixin, DeleteView):
    """
    Generic delete view for a gameday's staff pages, without a template.
    Subclasses must define:
        - model
    """

    template_name = None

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
        gameday = self.object
        if gameday.status != Gameday.STATUS_DRAFT and not decide(
            authz_actor(self.request),
            "league.configure",
            gameday,
            legacy=lambda: True,  # the page's own check applied the old rule
        ):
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

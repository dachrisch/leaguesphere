"""Add, clear and list one's own assignments."""

from datetime import date, datetime

from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views import View

from core.authz.views import CanRequiredMixin
from gamedays.models import Gameday, Gameinfo, GameOfficial
from officials.forms_selfservice import AddAssignmentForm
from officials.identity import acting_official_id
from officials.views import invalidate_game_officials_list_cache
from officials.models import Official

from ..events import (
    ACTION_ADD_ASSIGNMENT,
    ACTION_UNASSIGN,
    OUTCOME_BLOCKED,
    OUTCOME_SUCCESS,
    REASON_ALREADY_ASSIGNED,
    REASON_FUTURE_GAMEDAY,
    REASON_POSITION_TAKEN,
    record_request_event,
    row_game_scope,
)
from ..navigation import (
    ASSIGNMENTS_URL_NAME,
    _form_error_message,
    assignments_return_url,
    login_url_for,
    profile_gamelist_url,
    safe_next,
    season_from_request,
    selfservice_banner_context,
)
from ..policy import GameOfficialRowMixin, SelfServiceWriteMixin


class AddAssignmentView(SelfServiceWriteMixin, View):
    """Put oneself (staff: any official) on a game that has no entry yet.

    Self-service (D54): a referee adds an assignment for themselves only, the
    signed-in official's own context; ``target_official`` pins the write to
    ``acting_official_id``. Adding for someone else is ``officials.manage``,
    decided in ``SelfServiceWriteMixin.acts_for_others``.
    """

    # R3-1 view check: a referee changes only their own assignments.
    self_service = True
    template_name = "officials/selfservice/add_assignment.html"

    def get(self, request):
        season = season_from_request(request)
        gameday_id = request.GET.get("gameday") or None
        form = AddAssignmentForm(
            season=season,
            gameday_id=gameday_id,
            staff=self.acts_for_others(request),
        )
        return render(
            request,
            self.template_name,
            self._context(request, form, gameday_id, season),
        )

    def post(self, request):
        season = season_from_request(request)
        gameday_id = request.POST.get("gameday") or None
        staff = self.acts_for_others(request)
        form = AddAssignmentForm(
            request.POST,
            season=season,
            gameday_id=gameday_id,
            staff=staff,
        )
        if not form.is_valid():
            if not staff and gameday_id:
                try:
                    future_gameday = Gameday.objects.filter(
                        pk=gameday_id, date__gt=date.today()
                    ).first()
                except (TypeError, ValueError):
                    future_gameday = None
                if future_gameday is not None:
                    record_request_event(
                        request,
                        official=acting_official_id(request),
                        action=ACTION_ADD_ASSIGNMENT,
                        outcome=OUTCOME_BLOCKED,
                        reason=REASON_FUTURE_GAMEDAY,
                        season_id=future_gameday.season_id,
                        league_id=future_gameday.league_id,
                    )
            messages.error(request, _form_error_message(form))
            return render(
                request,
                self.template_name,
                self._context(request, form, gameday_id, season),
            )

        gameinfo = form.cleaned_data["gameinfo"]
        position = form.cleaned_data["position"]
        # The form narrows the queryset, but a crafted POST can still name
        # any game - re-check the date server-side for non-staff.
        if not staff and gameinfo.gameday.date > date.today():
            record_request_event(
                request,
                official=acting_official_id(request),
                action=ACTION_ADD_ASSIGNMENT,
                outcome=OUTCOME_BLOCKED,
                reason=REASON_FUTURE_GAMEDAY,
                season_id=gameinfo.gameday.season_id,
                league_id=gameinfo.gameday.league_id,
            )
            form.add_error(
                "gameinfo",
                _("officials.assignment.future_gameday"),
            )
            messages.error(request, _form_error_message(form))
            return render(
                request,
                self.template_name,
                self._context(request, form, gameday_id, season),
            )
        try:
            target = self.target_official(request)
        except Official.DoesNotExist:
            messages.error(request, _("officials.selfservice.official_id_required"))
            return render(
                request,
                self.template_name,
                self._context(request, form, gameday_id, season),
            )

        # GameOfficial has only an index on (gameinfo, position), not a unique
        # constraint: lock the game row so two concurrent adds for the same
        # game serialize and the check-then-create below cannot both win.
        blocked_reason = None
        with transaction.atomic():
            Gameinfo.objects.select_for_update().get(pk=gameinfo.pk)

            if GameOfficial.objects.filter(gameinfo=gameinfo, official=target).exists():
                blocked_reason = REASON_ALREADY_ASSIGNED
            elif GameOfficial.objects.filter(
                gameinfo=gameinfo, position=position
            ).exists():
                blocked_reason = REASON_POSITION_TAKEN
            else:
                GameOfficial.objects.create(
                    gameinfo=gameinfo, official=target, position=position
                )
        if blocked_reason is not None:
            record_request_event(
                request,
                official=target,
                action=ACTION_ADD_ASSIGNMENT,
                outcome=OUTCOME_BLOCKED,
                reason=blocked_reason,
                season_id=gameinfo.gameday.season_id,
                league_id=gameinfo.gameday.league_id,
            )
            if blocked_reason == REASON_ALREADY_ASSIGNED:
                messages.error(request, _("officials.assignment.already_assigned"))
            else:
                messages.error(request, _("officials.assignment.position_taken"))
            return render(
                request,
                self.template_name,
                self._context(request, form, gameday_id, season),
            )
        record_request_event(
            request,
            official=target,
            action=ACTION_ADD_ASSIGNMENT,
            outcome=OUTCOME_SUCCESS,
            season_id=gameinfo.gameday.season_id,
            league_id=gameinfo.gameday.league_id,
        )
        messages.success(
            request,
            _("officials.assignment.added")
            % {
                "position": position,
                "first_name": target.first_name,
                "last_name": target.last_name,
            },
        )
        return redirect(assignments_return_url(request))

    def _context(self, request, form, gameday_id, season):
        return {
            "form": form,
            "gameday_id": gameday_id,
            "season": season,
            # With no ``next`` the season we came in with is the only place
            # context we have, so the cancel link returns to that season's
            # list instead of silently jumping to the current one.
            "next_url": safe_next(
                request,
                default=reverse(
                    "view-officials-game-officials-appearance-for-year",
                    kwargs={"season": season},
                ),
            ),
            **selfservice_banner_context(request),
        }


class UnassignGameOfficialView(
    GameOfficialRowMixin, SelfServiceWriteMixin, CanRequiredMixin, View
):
    """Staff-only: clear the official of a row, keeping the typed name.

    Not the official's own context: ``game.assign_officials`` on the row's
    game, or ``officials.manage`` (R3-6), taken by the self-service gate.
    """

    template_name = "officials/selfservice/unassign_confirm.html"
    staff_only = True
    can_action = "game.assign_officials"

    def get(self, request, pk):
        row = get_object_or_404(GameOfficial, pk=pk)
        game = row.gameinfo
        return render(
            request,
            self.template_name,
            {
                "row": row,
                "home": game.gameresult_set.filter(isHome=True)
                .values_list("team__description", flat=True)
                .first(),
                "away": game.gameresult_set.filter(isHome=False)
                .values_list("team__description", flat=True)
                .first(),
                "next_url": safe_next(request, default=reverse(ASSIGNMENTS_URL_NAME)),
                **selfservice_banner_context(request),
            },
        )

    def post(self, request, pk):
        row = get_object_or_404(GameOfficial, pk=pk)
        season_id, league_id = row_game_scope(row)
        target_id = row.official_id
        GameOfficial.objects.filter(pk=row.pk).update(official=None)
        if target_id is not None:
            record_request_event(
                request,
                official=target_id,
                action=ACTION_UNASSIGN,
                outcome=OUTCOME_SUCCESS,
                season_id=season_id,
                league_id=league_id,
            )
        invalidate_game_officials_list_cache()
        messages.success(request, _("officials.assignment.unassigned"))
        return redirect(assignments_return_url(request))


class MyAssignmentsView(SelfServiceWriteMixin, View):
    """Internal target of the "Meine Einsätze" menu item.

    Self-service (D54): it reads only the signed-in official's own context
    (``acting_official_id``) and redirects to their gamelist; it writes nothing.
    The shared gate already sends visitors without a Moodle session to the
    login with ``?next=`` pointing back here. A logged-in official lands on
    their own gamelist for the current season, so the menu never has to link
    to the external offd.de page again.
    """

    # R3-1 view check: lands on the signed-in official's own gamelist.
    self_service = True

    def get(self, request):
        official_id = acting_official_id(request)
        official = (
            Official.objects.filter(pk=official_id).first()
            if official_id is not None
            else None
        )
        if official is None:
            # Staff pass through the gate without a Moodle session; they still
            # need one to have an "own" gamelist to land on.
            return redirect(login_url_for(request))
        return redirect(profile_gamelist_url(official, datetime.today().year))

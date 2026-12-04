"""Add, clear and list one's own assignments."""

from datetime import date, datetime

from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View

from gamedays.models import Gameinfo, GameOfficial
from officials.forms_selfservice import AddAssignmentForm
from officials.identity import acting_official_id
from officials.models import Official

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
from ..policy import SelfServiceWriteMixin


class AddAssignmentView(SelfServiceWriteMixin, View):
    """Put oneself (staff: any official) on a game that has no entry yet."""

    template_name = "officials/selfservice/add_assignment.html"

    def get(self, request):
        season = season_from_request(request)
        gameday_id = request.GET.get("gameday") or None
        form = AddAssignmentForm(
            season=season,
            gameday_id=gameday_id,
            staff=request.user.is_staff,
        )
        return render(
            request,
            self.template_name,
            self._context(request, form, gameday_id, season),
        )

    def post(self, request):
        season = season_from_request(request)
        gameday_id = request.POST.get("gameday") or None
        staff = request.user.is_staff
        form = AddAssignmentForm(
            request.POST,
            season=season,
            gameday_id=gameday_id,
            staff=staff,
        )
        if not form.is_valid():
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
            form.add_error(
                "gameinfo",
                "Für einen zukünftigen Spieltag kann kein Einsatz nachgetragen werden.",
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
            messages.error(request, "Bitte eine Offizielle-ID angeben.")
            return render(
                request,
                self.template_name,
                self._context(request, form, gameday_id, season),
            )

        # GameOfficial has only an index on (gameinfo, position), not a unique
        # constraint: lock the game row so two concurrent adds for the same
        # game serialize and the check-then-create below cannot both win.
        with transaction.atomic():
            Gameinfo.objects.select_for_update().get(pk=gameinfo.pk)

            if GameOfficial.objects.filter(gameinfo=gameinfo, official=target).exists():
                messages.error(
                    request, "Für dieses Spiel ist bereits ein Einsatz eingetragen."
                )
                return render(
                    request,
                    self.template_name,
                    self._context(request, form, gameday_id, season),
                )
            if GameOfficial.objects.filter(
                gameinfo=gameinfo, position=position
            ).exists():
                messages.error(
                    request,
                    "Diese Position ist bereits besetzt. "
                    'Bitte übernimm den vorhandenen Eintrag über "Mir zuordnen".',
                )
                return render(
                    request,
                    self.template_name,
                    self._context(request, form, gameday_id, season),
                )

            GameOfficial.objects.create(
                gameinfo=gameinfo, official=target, position=position
            )
        messages.success(
            request,
            f"Einsatz als {position} für {target.first_name} {target.last_name} nachgetragen.",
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


class UnassignGameOfficialView(SelfServiceWriteMixin, View):
    """Staff-only: clear the official of a row, keeping the typed name."""

    template_name = "officials/selfservice/unassign_confirm.html"
    staff_only = True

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
        GameOfficial.objects.filter(pk=row.pk).update(official=None)
        messages.success(request, "Zuordnung aufgehoben - der Name bleibt erhalten.")
        return redirect(assignments_return_url(request))


class MyAssignmentsView(SelfServiceWriteMixin, View):
    """Internal target of the "Meine Einsätze" menu item.

    The shared gate already sends visitors without a Moodle session to the
    login with ``?next=`` pointing back here. A logged-in official lands on
    their own gamelist for the current season, so the menu never has to link
    to the external offd.de page again.
    """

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

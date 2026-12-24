"""Club-manager referee reassignment view (#3242)."""

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import redirect
from django.utils.translation import gettext as _
from django.views import View

from core.authz import decide
from core.authz.errors import REFUSED_DETAIL
from core.authz.views import CanRequiredMixin, actor_for
from gamedays.models import Club, Team
from officials.models import Official
from officials.service.club_referees import (
    RefereeReassignmentRefused,
    reassign_club_referee,
)
from officials.service.moodle.team_writeback import DISABLED, FAILED, UNLINKED


class ClubRefereeReassignView(LoginRequiredMixin, CanRequiredMixin, View):
    """POST ``/club/<slug>/referees/reassign/``: move a referee within the club."""

    can_action = "club.manage"

    def get_can_object(self):
        if not hasattr(self, "_club"):
            self._club = Club.objects.get(slug=self.kwargs["slug"])
        return self._club

    def legacy_check(self):
        return bool(self.request.user.is_staff)

    def get_can_league(self, league):
        # A club is not narrowed by the session's active league.
        return None

    def _allowed(self, club) -> bool:
        actor, _league = actor_for(self.request)
        return decide(
            actor,
            self.can_action,
            club,
            None,
            legacy=lambda: bool(self.request.user.is_staff),
        )

    def _posted_int(self, name: str) -> int:
        try:
            return int(self.request.POST.get(name, ""))
        except (TypeError, ValueError) as error:
            raise Http404("invalid id") from error

    def post(self, request, *args, **kwargs):
        club = self.get_can_object()
        # CanRequiredMixin already decided on the same club in dispatch; this
        # recheck keeps the write self-contained and guards direct calls.
        if not self._allowed(club):
            raise PermissionDenied(REFUSED_DETAIL)
        official_id = self._posted_int("official_id")
        team_id = self._posted_int("team_id")
        try:
            official = Official.objects.select_related("team").get(pk=official_id)
            team = Team.objects.get(pk=team_id)
        except (Official.DoesNotExist, Team.DoesNotExist) as error:
            raise Http404("not found") from error
        try:
            outcome = reassign_club_referee(
                club=club,
                official=official,
                destination_team=team,
                actor=request.user,
            )
        except RefereeReassignmentRefused as error:
            raise PermissionDenied(REFUSED_DETAIL) from error
        if outcome.changed:
            name = f"{outcome.official.first_name} {outcome.official.last_name}".strip()
            team_name = outcome.new_team.description
            params = {"name": name, "team": team_name}
            status = outcome.moodle.status
            if status == DISABLED:
                messages.success(
                    request,
                    _(
                        "teammanager.club_referees.saved_writeback_disabled %(name)s %(team)s"
                    )
                    % params,
                )
            elif status == UNLINKED:
                messages.warning(
                    request,
                    _("teammanager.club_referees.saved_unlinked %(name)s %(team)s")
                    % params,
                )
            elif status == FAILED:
                messages.warning(
                    request,
                    _(
                        "teammanager.club_referees.saved_moodle_failed %(name)s %(team)s %(error)s"
                    )
                    % {**params, "error": outcome.moodle.error},
                )
            else:
                messages.success(
                    request,
                    _("teammanager.club_referees.saved_synced %(name)s %(team)s")
                    % params,
                )
        else:
            name = f"{outcome.official.first_name} {outcome.official.last_name}".strip()
            messages.info(
                request,
                _("teammanager.club_referees.unchanged %(name)s %(team)s")
                % {"name": name, "team": outcome.new_team.description},
            )
        return redirect("club-detail", slug=club.slug)

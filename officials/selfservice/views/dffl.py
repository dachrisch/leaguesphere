"""Clear a DFFL assignment while keeping the scorecard row."""

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _
from django.views import View

from gamedays.models import GameOfficial

from officials.views import invalidate_game_officials_list_cache

from ..events import (
    ACTION_DFFL_CLEAR,
    OUTCOME_BLOCKED,
    OUTCOME_SUCCESS,
    REASON_ROW_CHANGED,
    record_request_event,
)
from ..lookup import get_object_or_404
from ..navigation import dffl_return_url, selfservice_banner_context
from ..policy import RECLAIM_ERROR, SelfServiceWriteMixin, can_edit_game_official


class DfflGameDeleteView(SelfServiceWriteMixin, View):
    """Remove the official from one of their own DFFL assignments.

    The scorecard row itself is kept: only ``official`` is cleared, so name,
    position and game stay 1:1 and a later scorecard save cannot silently
    create a duplicate slot.

    Self-service (D54): a referee clears only their own assignment, checked in
    ``_get_row`` (``can_edit_game_official``: the mapped official). Clearing
    someone else's is ``officials.manage`` only: it unbinds an official's
    identity from the row (R3-6).
    """

    # R3-1 view check: a referee clears only their own assignment.
    self_service = True

    template_name = "officials/selfservice/delete_confirm.html"

    def get(self, request, pk):
        row = self._get_row(request, pk)
        game = row.gameinfo
        return render(
            request,
            self.template_name,
            {
                "row": row,
                "game": game,
                "home": game.gameresult_set.filter(isHome=True)
                .values_list("team__description", flat=True)
                .first(),
                "away": game.gameresult_set.filter(isHome=False)
                .values_list("team__description", flat=True)
                .first(),
                "next_url": dffl_return_url(
                    request, row.official, game.gameday.date.year
                ),
                **selfservice_banner_context(request),
            },
        )

    def post(self, request, pk):
        row = self._get_row(request, pk)
        official = row.official
        season = row.gameinfo.gameday.date.year
        scope = {
            "season_id": row.gameinfo.gameday.season_id,
            "league_id": row.gameinfo.gameday.league_id,
        }
        # The scorecard entry stays authoritative: clear only the assignment,
        # keeping name, position, game and every other value 1:1. The owner
        # check and this write are separate statements, so guard against a
        # reassignment landing in between (same pattern as the claim view).
        cleared = GameOfficial.objects.filter(
            pk=row.pk, official_id=row.official_id
        ).update(official=None)
        if cleared:
            record_request_event(
                request,
                official=official,
                action=ACTION_DFFL_CLEAR,
                outcome=OUTCOME_SUCCESS,
                **scope,
            )
            invalidate_game_officials_list_cache()
            messages.success(request, _("officials.dffl.unassigned"))
        else:
            record_request_event(
                request,
                official=official,
                action=ACTION_DFFL_CLEAR,
                outcome=OUTCOME_BLOCKED,
                reason=REASON_ROW_CHANGED,
                **scope,
            )
            messages.error(request, RECLAIM_ERROR)
        return redirect(dffl_return_url(request, official, season))

    def _get_row(self, request, pk) -> GameOfficial:
        row = get_object_or_404(
            GameOfficial.objects.select_related("gameinfo__gameday", "official"),
            pk=pk,
        )
        if not can_edit_game_official(
            request, row, acts_for_others=self.acts_for_others(request)
        ):
            raise PermissionDenied(_("officials.selfservice.not_owner"))
        return row

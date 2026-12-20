"""Claim or take over a ``GameOfficial`` row."""

from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views import View

from core.serializer_utils import Obfuscator
from gamedays.models import GameOfficial
from officials.identity import acting_official_id
from officials.views import invalidate_game_officials_list_cache
from officials.models import Official

from ..navigation import (
    ASSIGNMENTS_URL_NAME,
    CLAIM_URL_NAME,
    assignments_return_url,
    safe_next,
    selfservice_banner_context,
)
from ..events import (
    ACTION_CLAIM,
    OUTCOME_BLOCKED,
    OUTCOME_SUCCESS,
    REASON_NAME_MISMATCH,
    REASON_ROW_CHANGED,
    record_request_event,
    row_game_scope,
)
from ..lookup import get_object_or_404
from ..policy import RECLAIM_ERROR, SelfServiceWriteMixin, can_reclaim_official


class ClaimGameOfficialView(SelfServiceWriteMixin, View):
    """Claim an unassigned ``?`` row - or take over a mapped row whose typed
    name matches the Moodle official (staff: any row, any official).

    Unassigned rows use ``UPDATE … WHERE official IS NULL`` so two concurrent
    claims have exactly one winner; mapped rows are updated conditionally on
    their old official id. The typed name is never changed.

    Self-service (D54): a referee claims a row for themselves only, the
    signed-in official's own context; ownership is the typed-name proof in
    ``can_reclaim_official`` and ``target_official`` pins the target to
    ``acting_official_id``. Reassigning for someone else is
    ``officials.manage`` only, in every mode: binding a row to an official's
    identity (games credited, the licence record) needs the typed-name proof
    or the officials department, never ``game.assign_officials`` (R3-6).
    """

    # R3-1 view check: a referee claims rows only for themselves.
    self_service = True

    template_name = "officials/selfservice/claim_confirm.html"

    def get(self, request, pk):
        row = get_object_or_404(GameOfficial, pk=pk)
        return render(
            request,
            self.template_name,
            self._context(
                request, row, can_reclaim=self._can_reclaim_now(request, row)
            ),
        )

    def _can_reclaim_now(self, request, row) -> bool:
        """Can the confirm page offer the write form right now?

        Staff may overwrite any row, so they get the picker without having
        posted an ``official_id`` yet. A Moodle official needs a resolved
        target and a typed name that proves the row is theirs, whether it is
        mapped to somebody already or still an unassigned ``?`` row.
        """
        if self.acts_for_others(request):
            return True
        try:
            target = self.target_official(request)
        except Official.DoesNotExist:
            return False
        return can_reclaim_official(request, row, target, acts_for_others=False)

    def _can_reveal_name(self, request, row) -> bool:
        """Who may read the raw typed name on the confirm page?

        The list obfuscates other people's names, and the confirm page must
        not become a way to enumerate them by pk. Staff, the mapped official
        themselves and whoever passes the reclaim gate get the raw name;
        everybody else sees the obfuscated form.
        """
        if self.acts_for_others(request):
            return True
        if row.official_id is not None and row.official_id == acting_official_id(
            request
        ):
            return True
        try:
            target = self.target_official(request)
        except Official.DoesNotExist:
            return False
        return can_reclaim_official(request, row, target, acts_for_others=False)

    def post(self, request, pk):
        row = get_object_or_404(GameOfficial, pk=pk)
        target = self._target_or_error(request)
        if target is None:
            return redirect(reverse(CLAIM_URL_NAME, kwargs={"pk": pk}))
        is_mapped = row.official_id is not None
        row_kind = "mapped" if is_mapped else "unassigned"
        season_id, league_id = row_game_scope(row)
        if not can_reclaim_official(
            request, row, target, acts_for_others=self.acts_for_others(request)
        ):
            record_request_event(
                request,
                official=target,
                action=ACTION_CLAIM,
                outcome=OUTCOME_BLOCKED,
                reason=REASON_NAME_MISMATCH,
                season_id=season_id,
                league_id=league_id,
                metadata={"row_kind": row_kind},
            )
            messages.error(
                request,
                (
                    _("officials.claim.other_person_mapped")
                    if is_mapped
                    else _("officials.claim.name_mismatch")
                ),
            )
            return redirect(assignments_return_url(request))

        if is_mapped:
            # Conditional on the old id: a concurrent change makes this
            # write a no-op instead of silently stealing the row.
            claimed = GameOfficial.objects.filter(
                pk=row.pk, official_id=row.official_id
            ).update(official=target)
        else:
            claimed = GameOfficial.objects.filter(
                pk=row.pk, official__isnull=True
            ).update(official=target)
        if claimed:
            record_request_event(
                request,
                official=target,
                action=ACTION_CLAIM,
                outcome=OUTCOME_SUCCESS,
                season_id=season_id,
                league_id=league_id,
                metadata={"row_kind": row_kind},
            )
            invalidate_game_officials_list_cache()
            messages.success(
                request,
                _("officials.claim.assigned")
                % {
                    "first_name": target.first_name,
                    "last_name": target.last_name,
                },
            )
        else:
            record_request_event(
                request,
                official=target,
                action=ACTION_CLAIM,
                outcome=OUTCOME_BLOCKED,
                reason=REASON_ROW_CHANGED,
                season_id=season_id,
                league_id=league_id,
                metadata={"row_kind": row_kind},
            )
            messages.error(request, RECLAIM_ERROR)
        return redirect(assignments_return_url(request))

    def _target_or_error(self, request):
        try:
            return self.target_official(request)
        except Official.DoesNotExist:
            messages.error(request, _("officials.selfservice.official_id_required"))
            return None

    def _context(self, request, row, can_reclaim=True):
        game = row.gameinfo
        return {
            "row": row,
            "game": game,
            "home": game.gameresult_set.filter(isHome=True)
            .values_list("team__description", flat=True)
            .first(),
            "away": game.gameresult_set.filter(isHome=False)
            .values_list("team__description", flat=True)
            .first(),
            "is_mapped": row.official_id is not None,
            "can_reclaim": can_reclaim,
            "reveal_name": self._can_reveal_name(request, row),
            "obfuscated_name": (
                Obfuscator.obfuscate(*(row.name or "").split(" ")[:2])
                if row.name
                else ""
            ),
            # Validated target for the "Abbrechen" link; the hidden POST field
            # is revalidated by safe_next() when the form is submitted.
            "next_url": safe_next(request, default=reverse(ASSIGNMENTS_URL_NAME)),
            **selfservice_banner_context(request),
            # the official picker: whoever may reassign this row (R3-6)
            "is_staff": self.acts_for_others(request),
        }

"""The self-service write gate and the permission predicates.

One gate decides who may write: staff, or the official the Moodle session is
logged in as. Moodle users are always fixed to their own ``Official`` row - a
posted ``official_id`` is ignored for them - so a crafted form cannot write to
another official's data. Every write view added on top of this mixin inherits
that rule instead of repeating it.

The predicates here are moved verbatim from the old single module so the RBAC
work (#2594/#2601) can fold them into its policy kernel without a behaviour
change.
"""

from django.contrib import messages
from django.shortcuts import redirect

from core.authz import decide
from gamedays.models import GameOfficial
from gamedays.permissions import authz_actor
from officials.identity import acting_official_id, sign_in_official
from officials.models import Official
from officials.service.remember_me import RestoreResult

from .identity import (
    official_name_in_typed_name,
    restore_moodle_session,
    set_remember_cookie,
)
from .navigation import assignments_return_url, login_url_for

RECLAIM_ERROR = "Dieser Eintrag wurde bereits zugeordnet."


def is_officials_staff(request) -> bool:
    """May the actor act for any official? Staff today (the legacy check).

    ``decide()`` compares it with the kernel's ``officials.manage`` (R2-5,
    platform area ``officials-dept``): the officials department and
    ``SYSTEM_ADMIN``. Every staff test of the self-service runs through here.
    """
    return decide(
        authz_actor(request),
        "officials.manage",
        legacy=lambda: request.user.is_authenticated and request.user.is_staff,
    )


def can_edit_official(request, official_id: int) -> bool:
    """Staff may edit anyone; a Moodle user only their own row.

    Team accounts (a Django user named after a team) get read access through
    the name-revealing serializers but no write access, so they fall through
    to False here.
    """
    if is_officials_staff(request):
        return True
    return acting_official_id(request) == official_id


class SelfServiceWriteMixin:
    """Gate every self-service write: staff, or a Moodle-logged-in official.

    Anonymous visitors - and team accounts, which only ever had read access -
    are sent to the Moodle login with ``?next=`` pointing back here. Set
    ``staff_only = True`` on a view that even a logged-in official may not use.
    """

    staff_only = False

    def dispatch(self, request, *args, **kwargs):
        if is_officials_staff(request):
            return super().dispatch(request, *args, **kwargs)
        restored = RestoreResult(official_id=None, cookie_value=None, matched=False)
        if acting_official_id(request) is None:
            restored = restore_moodle_session(request)
            if restored.official_id is not None:
                sign_in_official(request, restored.official_id, rotate_session=False)
        if acting_official_id(request) is None:
            response = redirect(login_url_for(request))
        elif self.staff_only:
            messages.error(request, "Nur Staff kann diese Aktion ausführen.")
            response = redirect(assignments_return_url(request))
        else:
            response = super().dispatch(request, *args, **kwargs)
        if restored.cookie_value:
            # The restore already rotated the token server-side; hand the new
            # value back or the browser keeps a validator that no longer matches.
            set_remember_cookie(response, restored.cookie_value)
        return response

    def target_official(self, request) -> Official:
        """The official a write applies to.

        Moodle users are pinned to themselves no matter what the form posted;
        staff choose the target explicitly and get ``Official.DoesNotExist``
        when the posted id is missing or unusable, which the calling view turns
        into a form error.
        """
        if not is_officials_staff(request):
            return Official.objects.get(pk=acting_official_id(request))
        raw_id = (request.POST.get("official_id") or "").strip()
        try:
            return Official.objects.get(pk=int(raw_id))
        except (TypeError, ValueError) as error:
            raise Official.DoesNotExist(
                "official_id fehlt oder ist ungültig"
            ) from error


def can_take_over_typed_name(
    name: str | None, target: Official, current_owner: Official | None = None
) -> bool:
    """May ``target`` take a row typed ``name`` away from ``current_owner``?

    The acting official's *full* name must appear in the typed name, and a
    mapped row whose typed name already fits its current owner is not up for
    grabs: "Max Mustermann" must not take "Max Mustermann-Schmidt" from
    "Max Schmidt" just because both names are subsets of the typed string.
    Homonyms likewise keep their row.
    """
    if not official_name_in_typed_name(name, target):
        return False
    if current_owner is not None and official_name_in_typed_name(name, current_owner):
        return False
    return True


def can_reclaim_official(request, row: GameOfficial, target: Official) -> bool:
    """May ``target`` claim this row, mapped or not?

    Staff may reassign any row explicitly. For a Moodle official the typed
    scorecard name must prove the row is theirs (see
    ``can_take_over_typed_name``). That applies to unassigned ``?`` rows too -
    an empty ``official`` column is not proof that the typed name is free to
    claim. The typed name is only a weak hint, never proof of identity, so
    this gate is complemented by the conditional UPDATE in the write.
    """
    if is_officials_staff(request):
        return True
    current_owner = row.official if row.official_id is not None else None
    return can_take_over_typed_name(row.name, target, current_owner)

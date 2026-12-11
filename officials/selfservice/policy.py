"""The self-service write gate and the permission predicates (R3-6).

One gate decides who may write: whoever may act for other officials, or the
official the actor signs in as (the Moodle session, or ``Official.user`` with
``AUTHZ_OFFICIAL_LINK`` on). Officials are always fixed to their own
``Official`` row - a posted ``official_id`` is ignored for them - so a crafted
form cannot write to another official's data. Every write view added on top of
this mixin inherits that rule instead of repeating it.

Acting for others is a catalogue decision through ``decide()`` (D33), with
today's staff test as the legacy check, so nothing changes while the areas are
*off*:

- ``officials.manage`` (the officials department ``OFFICIALS_COORDINATOR`` and
  ``SYSTEM_ADMIN``, D13): import, manual entry, external games, any official;
- on a ``GameOfficial`` row also ``game.assign_officials`` on the row's game
  (its league admin, the officiating team, the signed-up referees, D30).

Each decision is taken once per request (cached on the request), so the shadow
evidence counts each choke point once. The gate puts a remembered official back
into the session (``restore_moodle_session``) *before* it decides, so a referee
who only holds the remember-me cookie acts as that official and is not bounced
to the login.
"""

from django.contrib import messages
from django.shortcuts import redirect
from django.utils.functional import SimpleLazyObject

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied

from core.authz import REFUSED_DETAIL, decide
from core.authz.adapters import check
from core.authz.views import CanRequiredMixin, actor_for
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


# request attributes: one decision per request and choke point
_STAFF_ATTR = "_officials_manage"
_ASSIGN_ATTR = "_officials_assign_rows"


def _legacy_staff(request) -> bool:
    """Today's rule, the legacy side of every decision here (removed in R7)."""
    return request.user.is_authenticated and request.user.is_staff


def is_officials_staff(request) -> bool:
    """May the actor act for any official? ``officials.manage`` (R3-6, D13).

    The officials department (``OFFICIALS_COORDINATOR``) and ``SYSTEM_ADMIN``
    (platform area ``officials-dept``); staff while the area is *off*. Decided
    once per request: every staff test of the self-service runs through here.
    """
    if not request.user.is_authenticated:
        # a grant needs a Django user, and the legacy rule a staff one: both
        # sides refuse, so a public page pays no rollout lookup
        return False
    held = getattr(request, _STAFF_ATTR, None)
    if held is None:
        held = decide(
            authz_actor(request),
            "officials.manage",
            legacy=lambda: _legacy_staff(request),
        )
        setattr(request, _STAFF_ATTR, held)
    return held


def may_write_game_officials(request, game, key=None) -> bool:
    """May the actor write a game's ``GameOfficial`` rows for anyone?

    ``officials.manage`` first (``is_officials_staff``), then
    ``game.assign_officials`` on the game (D30: the game's league admin, the
    officiating team, the referees signed up for its gameday). ``game`` may be
    lazy: while the ``scoring`` area is *off* it is never loaded. ``key``
    names the game for the per-request memo when ``game`` is lazy; by default
    its pk.
    """
    if is_officials_staff(request):
        return True
    memo = getattr(request, _ASSIGN_ATTR, None)
    if memo is None:
        memo = {}
        setattr(request, _ASSIGN_ATTR, memo)
    if key is None:
        key = getattr(game, "pk", None)
    if key not in memo:
        memo[key] = decide(
            authz_actor(request),
            "game.assign_officials",
            game,
            legacy=lambda: _legacy_staff(request),
        )
    return memo[key]


def can_edit_official(request, official_id: int) -> bool:
    """Officials staff (``officials.manage``) may edit anyone; an official only
    their own row.

    Team accounts (a Django user named after a team) get read access through
    the name-revealing serializers but no write access, so they fall through
    to False here.
    """
    if is_officials_staff(request):
        return True
    return acting_official_id(request) == official_id


def can_edit_game_official(request, row: GameOfficial, *, acts_for_others) -> bool:
    """A ``GameOfficial`` row: whoever may write the game's officials (the
    caller's ``acts_for_others`` answer for this row, see
    ``may_write_game_officials``), or the official the row is mapped to."""
    return acts_for_others or acting_official_id(request) == row.official_id


class OfficialsManageMixin(CanRequiredMixin):
    """``officials.manage`` (R3-6, D13): the officials department and
    ``SYSTEM_ADMIN``; staff while the ``officials-dept`` area is *off*. An
    anonymous visitor goes to the login, anyone else refused gets a 403, as
    with the ``LoginRequiredMixin``/``UserPassesTestMixin`` pair before."""

    can_action = "officials.manage"

    def legacy_check(self) -> bool:
        return self.request.user.is_staff

    def dispatch(self, request, *args, **kwargs):
        # The department's pages have no league (an upload names none): decide
        # without the request's active league, so a league admin's league
        # grant of officials.manage never opens them (plan R3-6, D13).
        actor, _league = actor_for(request)
        if not check(actor, self.can_action, None, None, self.legacy_check):
            if actor.is_anonymous:
                return redirect_to_login(request.get_full_path())
            raise PermissionDenied(REFUSED_DETAIL)
        return super(CanRequiredMixin, self).dispatch(request, *args, **kwargs)


class OfficialsDeptMixin(OfficialsManageMixin):
    """``officials.manage`` for the department's pages, which the ``offd``
    account used before ``OFFICIALS_COORDINATOR`` (D13); that username stays
    only in the legacy check, removed in R7."""

    def legacy_check(self) -> bool:
        user = self.request.user
        return user.is_staff or user.username == "offd"


class SelfServiceWriteMixin:
    """Gate every self-service write: acting for others, or a signed-in official.

    Anonymous visitors - and team accounts, which only ever had read access -
    are sent to the Moodle login with ``?next=`` pointing back here. Set
    ``staff_only = True`` on a view that even a signed-in official may not use.

    A view that is not the official's own context declares its catalogue
    action with ``CanRequiredMixin`` *after* this mixin: the gate takes that
    decision (``acts_for_others``) and keeps the self-service answers for a
    refusal (the Moodle login, or a message), so the mixin's own dispatch does
    not decide a second time.
    """

    staff_only = False

    def acts_for_others(self, request) -> bool:
        """May the actor act for other officials here? ``officials.manage``."""
        return is_officials_staff(request)

    def dispatch(self, request, *args, **kwargs):
        restored = RestoreResult(official_id=None, cookie_value=None, matched=False)
        if is_officials_staff(request):
            # officials.manage is a user's grant: no official needed, and the
            # department keeps its own session (no restore, as before).
            return self._dispatch_view(request, *args, **kwargs)
        # The remembered official before any decision that can depend on the
        # official (the row's game.assign_officials, D30).
        if acting_official_id(request) is None:
            restored = restore_moodle_session(request)
            if restored.official_id is not None:
                sign_in_official(request, restored.official_id, rotate_session=False)
        if self.acts_for_others(request):
            response = self._dispatch_view(request, *args, **kwargs)
        elif acting_official_id(request) is None:
            response = redirect(login_url_for(request))
        elif self.staff_only:
            messages.error(request, "Nur Staff kann diese Aktion ausführen.")
            response = redirect(assignments_return_url(request))
        else:
            response = self._dispatch_view(request, *args, **kwargs)
        if restored.cookie_value:
            # The restore already rotated the token server-side; hand the new
            # value back or the browser keeps a validator that no longer matches.
            set_remember_cookie(response, restored.cookie_value)
        return response

    def _dispatch_view(self, request, *args, **kwargs):
        # Skip CanRequiredMixin's dispatch: the gate above took its decision.
        after = CanRequiredMixin if isinstance(self, CanRequiredMixin) else None
        if after is None:
            return super().dispatch(request, *args, **kwargs)
        return super(after, self).dispatch(request, *args, **kwargs)

    def target_official(self, request) -> Official:
        """The official a write applies to.

        Officials are pinned to themselves no matter what the form posted.
        The officials department (``officials.manage``) chooses the target
        explicitly and gets ``Official.DoesNotExist`` when the posted id is
        missing or unusable, which the calling view turns into a form error.
        Whoever acts for others only through a game's ``game.assign_officials``
        (a signed-up referee, a team manager) chooses a target by posting one;
        without one the write is their own.
        """
        raw_id = (request.POST.get("official_id") or "").strip()
        chooses = is_officials_staff(request) or (
            bool(raw_id) and self.acts_for_others(request)
        )
        if not chooses:
            return Official.objects.get(pk=acting_official_id(request))
        try:
            return Official.objects.get(pk=int(raw_id))
        except (TypeError, ValueError) as error:
            raise Official.DoesNotExist(
                "official_id fehlt oder ist ungültig"
            ) from error


class GameOfficialRowMixin:
    """For a view on one ``GameOfficial`` row (``pk`` in the URL): acting for
    others is also ``game.assign_officials`` on the row's game.

    The game is loaded lazily: while the ``scoring`` area is *off* (and for
    the officials department) the gate costs no query.
    """

    def row_game(self):
        game = getattr(self, "_row_game", None)
        if game is None:
            pk = self.kwargs.get("pk")

            def load():
                row = (
                    GameOfficial.objects.select_related("gameinfo__gameday")
                    .filter(pk=pk)
                    .first()
                )
                return row.gameinfo if row is not None else None

            game = SimpleLazyObject(load)
            self._row_game = game
        return game

    def get_can_object(self):
        return self.row_game()

    def acts_for_others(self, request) -> bool:
        return may_write_game_officials(
            request, self.row_game(), key=("row", self.kwargs.get("pk"))
        )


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


def can_reclaim_official(
    request, row: GameOfficial, target: Official, acts_for_others=None
) -> bool:
    """May ``target`` claim this row, mapped or not?

    Whoever may write the game's officials (``may_write_game_officials``, or
    the caller's ``acts_for_others`` answer for this row) may reassign any row
    explicitly. For a Moodle official the typed
    scorecard name must prove the row is theirs (see
    ``can_take_over_typed_name``). That applies to unassigned ``?`` rows too -
    an empty ``official`` column is not proof that the typed name is free to
    claim. The typed name is only a weak hint, never proof of identity, so
    this gate is complemented by the conditional UPDATE in the write.
    """
    if acts_for_others is None:
        acts_for_others = may_write_game_officials(request, row.gameinfo)
    if acts_for_others:
        return True
    current_owner = row.official if row.official_id is not None else None
    return can_take_over_typed_name(row.name, target, current_owner)

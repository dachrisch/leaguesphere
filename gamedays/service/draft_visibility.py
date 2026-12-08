"""Who may see DRAFT gamedays and their games, and who may create a gameday.

R0-3 (D15, D29): until the ``gamedays`` area is governed by ``can()``, a
DRAFT gameday and every game of it is visible to staff and to the gameday's
author only; everyone else (anonymous included) sees nothing of it. The same
helper serves every read route so the rule cannot drift.
"""

from django.db.models import Q
from django.http import Http404
from django.utils.cache import patch_cache_control, patch_vary_headers
from rest_framework.permissions import BasePermission

# ``Gameday.author`` used to default to pk 1 (``SET_DEFAULT``): a deleted
# author's gamedays collapsed onto user 1. That row is *not* an author, so the
# author rule must never make user 1 a draft reader or creator by accident.
LEGACY_DEFAULT_AUTHOR_ID = 1


def _is_staff(user) -> bool:
    return bool(user is not None and user.is_authenticated and user.is_staff)


def _is_author_candidate(user) -> bool:
    return bool(
        user is not None
        and user.is_authenticated
        and user.pk != LEGACY_DEFAULT_AUTHOR_ID
    )


def hidden_q(user, gameday_path=""):
    """The ``Q`` matching rows ``user`` may not see, or ``None`` for staff."""
    from gamedays.models import Gameday

    if _is_staff(user):
        return None
    hidden = Q(**{f"{gameday_path}status": Gameday.STATUS_DRAFT})
    if _is_author_candidate(user):
        hidden &= ~Q(**{f"{gameday_path}author": user.pk})
    return hidden


def hide_drafts(queryset, user, gameday_path=""):
    """``queryset`` without the DRAFT gamedays (and their rows) ``user`` may not see.

    ``gameday_path`` is the lookup path from the queryset's model to its
    gameday: ``""`` for ``Gameday``, ``"gameday__"`` for ``Gameinfo``,
    ``"gameinfo__gameday__"`` for rows hanging off a game.
    """
    hidden = hidden_q(user, gameday_path)
    return queryset if hidden is None else queryset.exclude(hidden)


def raise_if_game_hidden(user, game_id):
    """404 when ``game_id`` is a game of a draft ``user`` may not see.

    An unknown id passes through so each route keeps its own not-found answer.
    """
    from gamedays.models import Gameinfo

    hidden = hidden_q(user, "gameday__")
    if hidden is not None and Gameinfo.objects.filter(hidden, pk=game_id).exists():
        raise Http404("No game found")


def raise_if_gameday_hidden(user, gameday_id):
    """404 when ``gameday_id`` is a draft ``user`` may not see."""
    from gamedays.models import Gameday

    hidden = hidden_q(user)
    if hidden is not None and Gameday.objects.filter(hidden, pk=gameday_id).exists():
        raise Http404("No gameday found")


def visible_scope(user) -> str:
    """The actor's draft scope as a string, for ETags: one URL, one scope, one ETag."""
    if _is_staff(user):
        return "staff"
    if _is_author_candidate(user):
        return f"author:{user.pk}"
    return ""


def may_create_gameday(user) -> bool:
    """D15: staff, or a user who has authored a gameday before."""
    from gamedays.models import Gameday

    if _is_staff(user):
        return True
    if not _is_author_candidate(user):
        return False
    return Gameday.objects.filter(author=user.pk).exists()


class MayCreateGameday(BasePermission):
    """Interim create gate (D15). Replaced by ``gameday.create`` once the area is on."""

    message = "Only staff and gameday authors may create a gameday."

    def has_permission(self, request, view):
        return may_create_gameday(request.user)


def mark_actor_dependent(response):
    """The body depends on who asks: never share it through a cache."""
    patch_cache_control(response, private=True)
    patch_vary_headers(response, ("Authorization", "Cookie"))
    return response


class ActorDependentMixin:
    # DRF view mixin: GET bodies differ per actor, so they are ``private``.
    # (A comment, not a docstring: drf-spectacular copies docstrings into the
    # OpenAPI descriptions.)

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        if request.method in ("GET", "HEAD"):
            mark_actor_dependent(response)
        return response

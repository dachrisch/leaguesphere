"""Who may see DRAFT gamedays and their games, and who may create a gameday.

R0-3 (D15, D29) first hid drafts from everyone but staff and the author. R5-1
(D12, D29) turns this module into the **single** visibility rule: the public
predicate is ``status != DRAFT`` for everyone; a DRAFT gameday is visible to
its author, or — in a league whose ``visibility`` area is *on* — to an actor
holding ``gameday.read_draft`` there (or a platform grant).

Everything is gated per league by the rollout switch (D33): while a league's
``visibility`` mode is *off* (or *shadow* — legacy decides) the R0-3 rule is
used unchanged, so a wave with every area *off* produces zero diffs. In
*shadow* the legacy answer is kept and both id sets are compared through
``core.authz.shadow_compare`` (the plan compares ids for ``visibility``), so
the stage rehearsal counts visibility decisions. Only *on* applies
``visible_q``.

The module imports no ``access`` code: the switch comes from
``core.authz.mode_for`` and the grant scopes from ``core.authz.scopes_for``.
Every read route (the API views, the HTML list/detail, result views, the
liveticker and the game feed) already calls :func:`hide_drafts` /
:func:`raise_if_*`, so they inherit the rule without their own copies of it.
"""

from dataclasses import dataclass
from typing import FrozenSet

from django.db.models import Q
from django.http import Http404
from django.utils.cache import patch_cache_control, patch_vary_headers
from rest_framework.permissions import BasePermission

from core.authz import OFF, ON, SHADOW, Actor, mode_for, scopes_for, shadow_compare

# ``Gameday.author`` used to default to pk 1 (``SET_DEFAULT``): a deleted
# author's gamedays collapsed onto user 1. That row is *not* an author, so the
# author rule must never make user 1 a draft reader or creator by accident.
LEGACY_DEFAULT_AUTHOR_ID = 1

# The catalogue action a draft read needs. ``gameday.read`` is a public read;
# ``policy.can`` falls back to this one for a draft (R1-3).
READ_DRAFT = "gameday.read_draft"

# The actor cache key: one rule (rollout rows + grants) per request.
_RULE_KEY = "gameday_draft_rule"


def _is_staff(user) -> bool:
    return bool(
        user is not None and getattr(user, "is_authenticated", False) and user.is_staff
    )


def _is_author_candidate(user) -> bool:
    return bool(
        user is not None
        and getattr(user, "is_authenticated", False)
        and user.pk != LEGACY_DEFAULT_AUTHOR_ID
    )


def _actor(who) -> Actor:
    """Accept an ``Actor`` or a Django user.

    The old R0-3 helper took a user; every existing call site keeps working.
    A passed ``Actor`` is used as is (the API's ``authz_actor``), and a user
    carries the actor it was built for, so a route that calls the helper twice
    (the liveticker) still loads the rollout and grants once per request.
    """
    if isinstance(who, Actor):
        return who
    if who is None:
        return Actor()
    cached = getattr(who, "_authz_actor", None)
    if isinstance(cached, Actor):
        return cached
    actor = Actor(user=who)
    if getattr(who, "is_authenticated", False):
        who._authz_actor = actor
    return actor


@dataclass(frozen=True)
class _Rule:
    """The draft-visibility rule resolved for one actor and request.

    ``on_leagues`` are *on*: the new rule decides there. A league without a
    ``visibility`` row is *off*; ``shadow`` leagues keep the legacy answer and
    are compared.
    """

    on_leagues: FrozenSet[int]
    shadow_leagues: FrozenSet[int]
    staff: bool
    author_ok: bool
    platform: bool
    grant_leagues: FrozenSet[int]


# The rollout map ``access.service.rollout.modes_for`` caches on the actor for
# the request: ``{(scope_key, area): mode}``. It is this request's scratch
# space (``Actor.cache``); reading it is how a lower app sees the switch
# without importing ``access``. ``mode_for`` loads and caches it.
_ROLLOUT_KEY = "rollout"
_AREA = "visibility"


def _league_modes(actor: Actor) -> dict:
    """``{league_id: mode}`` for leagues with a ``visibility`` row, one query.

    The map is the request's cached rollout load; a league with no row is
    *off*. Priming it through the port costs the one cached load, and nothing
    per league.
    """
    if _ROLLOUT_KEY not in actor.cache:
        # prime the shared per-request rollout map through the port (one query,
        # or none when no policy/rows are registered: then everything is off)
        mode_for(actor, READ_DRAFT, None, None)
    cached = actor.cache.get(_ROLLOUT_KEY) or {}
    modes = {}
    for (scope_key, area), mode in cached.items():
        if area != _AREA or scope_key == "sys":
            continue
        try:
            modes[int(scope_key.split(":", 1)[1])] = mode
        except (
            AttributeError,
            IndexError,
            ValueError,
        ):  # pragma: no cover -- scope_key is model-owned
            # scope_key is model-owned (`league:<id>`); a malformed one is no row
            continue
    return modes


def _rule(actor: Actor) -> _Rule | None:
    """Resolve the rule for ``actor``; ``None`` for a non-user (public only).

    Off costs the one cached rollout load and no grants query (every rule
    agrees there); once a league is *on*/*shadow* the grant scopes add the one
    authorization query. Anonymous spends nothing.
    """
    if not actor.is_user:
        return None
    cached = actor.cache.get(_RULE_KEY)
    if cached is not None:
        return cached
    staff = _is_staff(actor.user)
    author_ok = _is_author_candidate(actor.user)
    modes = _league_modes(actor)
    on = frozenset(pk for pk, mode in modes.items() if mode == ON)
    shadow = frozenset(pk for pk, mode in modes.items() if mode == SHADOW)
    if not on and not shadow:
        # Everything is off/shadow: R0-3 decides, and no grant can change it.
        rule = _Rule(
            on_leagues=frozenset(),
            shadow_leagues=frozenset(),
            staff=staff,
            author_ok=author_ok,
            platform=False,
            grant_leagues=frozenset(),
        )
        actor.cache[_RULE_KEY] = rule
        return rule
    scopes = scopes_for(actor, READ_DRAFT)
    rule = _Rule(
        on_leagues=on,
        shadow_leagues=shadow,
        staff=staff,
        author_ok=author_ok,
        platform=scopes.platform,
        grant_leagues=frozenset(scopes.league_ids),
    )
    actor.cache[_RULE_KEY] = rule
    return rule


def _field(gameday_path: str, name: str) -> str:
    return f"{gameday_path}{name}"


def visible_q(who, gameday_path: str = "", *, legacy_public: bool = False) -> Q:
    """The ``Q`` matching the rows ``who`` may see (R5-1).

    Anonymous: ``status != DRAFT`` only, never a rollout lookup (+0 queries).
    A non-user actor is treated the same. ``gameday_path`` is the lookup path
    from the queryset's model to its gameday: ``""`` for ``Gameday``,
    ``"gameday__"`` for ``Gameinfo``, ``"gameinfo__gameday__"`` for rows
    hanging off a game.

    ``legacy_public=True`` is a public route (D3: the game-progress feed): it
    stays "published only" in every mode, because a public answer must never
    depend on a switch.
    """
    public = ~Q(**{_field(gameday_path, "status"): "DRAFT"})
    if legacy_public:
        # A public route (the game-progress feed, D3) never widens: drafts stay
        # hidden for everyone in every mode, and it pays no rollout/grant query.
        return public
    actor = _actor(who)
    rule = _rule(actor)
    if rule is None:
        return public

    author = _field(gameday_path, "author")
    league = _field(gameday_path, "league_id")
    user_id = actor.user_id

    draft = Q(pk__in=[])
    if rule.author_ok and user_id is not None:
        draft |= Q(**{author: user_id})
    if rule.platform and rule.on_leagues:
        draft |= Q(**{league + "__in": list(rule.on_leagues)})
    elif rule.grant_leagues and rule.on_leagues:
        held = rule.on_leagues & rule.grant_leagues
        if held:
            draft |= Q(**{league + "__in": list(held)})
    if rule.staff:
        if not rule.on_leagues:
            # R0-3, every league off/shadow: staff see every draft
            return Q()
        # R0-3: staff see the drafts in every league that is not on
        draft |= ~Q(**{league + "__in": list(rule.on_leagues)})
    return public | draft


def gameday_visible(who, status, author_id, league_id, gameday_pk=None) -> bool:
    """Is one gameday (given its fields) visible to ``who``? (R5-1, 404 rule)

    No extra query beyond the one :func:`_rule` may load; the caller passes the
    fields it already read. A *shadow* league records the legacy-vs-kernel
    comparison here too, so the detail routes' decisions reach the counters.
    """
    from gamedays.models import Gameday

    if status != Gameday.STATUS_DRAFT:
        return True
    actor = _actor(who)
    rule = _rule(actor)
    if rule is None:
        return False
    author = bool(
        rule.author_ok and actor.user_id is not None and author_id == actor.user_id
    )
    if league_id in rule.shadow_leagues:
        new_ok = bool(author or rule.platform or league_id in rule.grant_leagues)
        legacy_ok = bool(rule.staff or author)
        shadow_compare(
            actor,
            READ_DRAFT,
            Gameday(pk=gameday_pk, author_id=author_id, league_id=league_id),
            league_id,
            legacy_ok,
            new_ok,
        )
        return legacy_ok
    if author:
        return True
    if league_id in rule.on_leagues:
        return rule.platform or league_id in rule.grant_leagues
    return bool(rule.staff)


def _record_shadow(
    queryset, actor: Actor, gameday_path: str, *, legacy_public=False
) -> None:
    """In *shadow*, record legacy vs kernel ids for the page's drafts.

    One ids-only query, and only when a league of the page is *shadow*: *off*
    and *on* pay nothing, and a public route (``legacy_public``) hides every
    draft in both rules, so it has nothing to compare.
    """
    rule = actor.cache.get(_RULE_KEY)
    if legacy_public or rule is None or not rule.shadow_leagues or not actor.is_user:
        return
    from gamedays.models import Gameday

    status = _field(gameday_path, "status")
    league = _field(gameday_path, "league_id")
    author = _field(gameday_path, "author")
    gameday_pk = _field(gameday_path, "pk")
    rows = queryset.filter(
        **{status: "DRAFT", league + "__in": list(rule.shadow_leagues)}
    ).values_list(gameday_pk, author, league)
    seen = set()
    for gameday_id, author_id, league_id in rows:
        if gameday_id in seen:
            continue
        seen.add(gameday_id)
        legacy_ok = bool(rule.staff or (rule.author_ok and author_id == actor.user_id))
        new_ok = bool(
            (rule.author_ok and author_id == actor.user_id)
            or rule.platform
            or league_id in rule.grant_leagues
        )
        shadow_compare(
            actor,
            READ_DRAFT,
            Gameday(pk=gameday_id, author_id=author_id, league_id=league_id),
            league_id,
            legacy_ok,
            new_ok,
        )


def hide_drafts(queryset, user, gameday_path="", *, legacy_public=False):
    """``queryset`` without the rows ``user`` may not see (R0-3 → R5-1).

    Uses :func:`visible_q`; in *shadow* it also records the per-id comparison.
    """
    actor = _actor(user)
    q = visible_q(actor, gameday_path, legacy_public=legacy_public)
    _record_shadow(queryset, actor, gameday_path, legacy_public=legacy_public)
    return queryset.filter(q)


def raise_if_game_hidden(user, game_id):
    """404 when ``game_id`` is a draft ``user`` may not see (R0-3 → R5-1).

    An unknown id passes through so each route keeps its own not-found answer.
    The rule is resolved first: a staff actor with no league on cannot hide a
    draft (R0-3), so it returns without reading the row.
    """
    from gamedays.models import Gameinfo

    actor = _actor(user)
    rule = _rule(actor)
    if (
        rule is not None
        and rule.staff
        and not rule.on_leagues
        and not rule.shadow_leagues
    ):
        return
    row = (
        Gameinfo.objects.filter(pk=game_id)
        .values(
            "gameday__pk",
            "gameday__status",
            "gameday__author_id",
            "gameday__league_id",
        )
        .first()
    )
    if row is None:
        return
    if not gameday_visible(
        actor,
        row["gameday__status"],
        row["gameday__author_id"],
        row["gameday__league_id"],
        gameday_pk=row["gameday__pk"],
    ):
        raise Http404("No game found")


def raise_if_gameday_hidden(user, gameday_id):
    """404 when ``gameday_id`` is a draft ``user`` may not see (R0-3 → R5-1).

    Same early return as :func:`raise_if_game_hidden`: an off staff actor does
    not read the row at all.
    """
    from gamedays.models import Gameday

    actor = _actor(user)
    rule = _rule(actor)
    if (
        rule is not None
        and rule.staff
        and not rule.on_leagues
        and not rule.shadow_leagues
    ):
        return
    row = (
        Gameday.objects.filter(pk=gameday_id)
        .values("status", "author_id", "league_id")
        .first()
    )
    if row is None:
        return
    if not gameday_visible(
        actor,
        row["status"],
        row["author_id"],
        row["league_id"],
        gameday_pk=gameday_id,
    ):
        raise Http404("No gameday found")


def visible_scope(user) -> str:
    """The actor's draft scope as a string, for ETags: one URL, one scope, one ETag.

    While every league is *off* this is exactly R0-3's string. Once a league is
    *on*, it names the effective grant too, so two actors with different grants
    never share an ETag for one URL. It reads the rule only when a caller has
    already resolved it (``hide_drafts`` does first); otherwise it stays the
    legacy string and costs no query.
    """
    actor = _actor(user)
    if not actor.is_user:
        return ""
    rule = actor.cache.get(_RULE_KEY)
    user_obj = actor.user
    if rule is None:
        # never decided in this request: the R0-3 string, no query
        if _is_staff(user_obj):
            return "staff"
        if _is_author_candidate(user_obj):
            return f"author:{user_obj.pk}"
        return ""
    if not rule.on_leagues:
        if rule.staff:
            return "staff"
        if rule.author_ok:
            return f"author:{user_obj.pk}"
        return ""
    parts = ["on:" + ",".join(str(pk) for pk in sorted(rule.on_leagues))]
    if rule.staff:
        parts.insert(0, "staff")
    if rule.platform:
        parts.insert(0, "sys")
    elif rule.grant_leagues:
        parts.insert(
            0,
            "grant:" + ",".join(str(pk) for pk in sorted(rule.grant_leagues)),
        )
    if rule.author_ok:
        # authorship widens per user: two authors must not share a scope
        parts.append(f"author:{user_obj.pk}")
    return "|".join(parts)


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

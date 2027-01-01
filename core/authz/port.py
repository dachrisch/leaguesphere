"""The authorization port: lower layers ask ``can()`` without importing ``access``.

``access`` registers its policy in ``AccessConfig.ready()``. ``gamedays``,
``officials`` and ``passcheck`` import only this module.
"""

import logging
from dataclasses import dataclass
from typing import Any, Callable, FrozenSet, Optional

from core.authz.actor import Actor
from core.authz.errors import PolicyNotRegistered


@dataclass(frozen=True)
class Scopes:
    """Where an actor holds an action.

    ``platform`` means everywhere (a ``sys`` grant); otherwise the league,
    club, team and association ids in which the action is held. ``visible_to``
    querysets filter on it.
    """

    platform: bool = False
    league_ids: FrozenSet[int] = frozenset()
    team_ids: FrozenSet[int] = frozenset()
    club_ids: FrozenSet[int] = frozenset()
    association_ids: FrozenSet[int] = frozenset()


NO_SCOPES = Scopes()

OFF, SHADOW, ON = "off", "shadow", "on"
MODES = (OFF, SHADOW, ON)

logger = logging.getLogger("authz.shadow")

CanFn = Callable[[Actor, str, Any, Optional[Any]], bool]
ScopesFn = Callable[[Actor, str], Scopes]

RolloutFn = Callable[[Actor, str, Any, Optional[Any]], str]
# (actor, action, obj, league, legacy result, kernel result) -> None
ShadowFn = Callable[[Actor, str, Any, Optional[Any], bool, bool], None]
# (actor, action, obj, league) -> None: records a write (D5)
WriteAuditFn = Callable[[Actor, str, Any, Optional[Any]], None]
# (actor, action, obj, league) -> bool: may that write be recorded?
WriteAuditAppliesFn = Callable[[Actor, str, Any, Optional[Any]], bool]
# (action, obj, league, legacy thunk) -> QuerySet of active users
HoldersFn = Callable[[str, Any, Optional[Any], Callable[[], Any]], Any]

_can: Optional[CanFn] = None
_scopes_for: Optional[ScopesFn] = None
_rollout: Optional[RolloutFn] = None
_shadow: Optional[ShadowFn] = None
_write_audit: Optional[WriteAuditFn] = None
_write_audit_applies: Optional[WriteAuditAppliesFn] = None
_holders: Optional[HoldersFn] = None


def register_policy(can: CanFn, scopes_for: ScopesFn) -> None:
    """Install the policy. The last registration wins (``ready()`` may rerun)."""
    global _can, _scopes_for
    _can, _scopes_for = can, scopes_for


def register_rollout(rollout_mode: RolloutFn) -> None:
    """Install the lookup ``(actor, action, obj, league) -> "off"|"shadow"|"on"``."""
    global _rollout
    _rollout = rollout_mode


def register_shadow(recorder: Optional[ShadowFn]) -> None:
    """Install the shadow comparator (R2-5), or ``None`` to remove it.

    In *shadow* ``decide()`` hands every compared decision to it, agreements
    included, so it can count decisions per league and area (the R43 floor)
    and classify disagreements. Without one, ``decide()`` logs a disagreement
    itself, as before.
    """
    global _shadow
    _shadow = recorder


def register_write_audit(
    recorder: Optional[WriteAuditFn],
    applies: Optional[WriteAuditAppliesFn] = None,
) -> None:
    """Install the write audit (D5), or ``None`` to remove it.

    ``access`` registers one that writes an ``AuditEvent`` when a
    ``SYSTEM_ADMIN`` writes in a league whose area is *on*. ``applies`` answers
    before the write whether ``recorder`` may record it, from what is cached on
    the actor, so a write that can never be audited opens no transaction for it.
    """
    global _write_audit, _write_audit_applies
    _write_audit, _write_audit_applies = recorder, applies


def write_audit_applies(
    actor: Actor, action: str, obj: Any = None, league: Optional[Any] = None
) -> bool:
    """May a write of ``action`` on ``obj`` be recorded? ``obj`` may be ``None``
    for a write that creates it. False without a recorder."""
    if _write_audit is None:
        return False
    if _write_audit_applies is None:
        return True
    return bool(_write_audit_applies(actor, action, obj, league))


def audit_write(
    actor: Actor, action: str, obj: Any = None, league: Optional[Any] = None
) -> None:
    """Hand a write that was allowed to the write audit (D5, R48).

    A write choke point calls it after the write, inside the write's
    ``transaction.atomic``, so a write is never committed without its audit
    row; it opens that transaction when ``write_audit_applies`` says so.
    Without a registered recorder it does nothing. Unlike the shadow
    comparator, a failure is not swallowed: the transaction rolls back.
    """
    if _write_audit is not None:
        _write_audit(actor, action, obj, league)


def register_holders(fn: Optional[HoldersFn]) -> None:
    """Install the recipient lookup ``(action, obj, league, legacy) -> QuerySet``."""
    global _holders
    _holders = fn


def unregister_policy() -> None:
    """Remove the policy and the rollout lookup (tests); the comparator stays."""
    global _can, _scopes_for, _rollout
    _can = _scopes_for = _rollout = None


def holders_of(
    action: str,
    obj: Any = None,
    league: Optional[Any] = None,
    *,
    legacy: Callable[[], Any],
) -> Any:
    """The active users who hold ``action`` at the object's or league's scope.

    Follows the rollout mode like ``decide()``: *on* returns the users whose
    grants allow the action there (system admins only if nobody closer holds
    it); *off* and *shadow* return the queryset ``legacy()`` gives.
    """
    if _holders is None:
        raise PolicyNotRegistered("no holders resolver registered")
    return _holders(action, obj, league, legacy=legacy)


def unregister_shadow() -> None:
    """Remove the shadow comparator (tests); the policy stays."""
    register_shadow(None)


def policy_registered() -> bool:
    return _can is not None


def can(
    actor: Actor, action: str, obj: Any = None, league: Optional[Any] = None
) -> bool:
    """May ``actor`` do ``action`` on ``obj`` (in ``league``)?

    Raises ``PolicyNotRegistered`` when no policy is installed, so a missing
    wiring fails loudly instead of silently allowing or denying.
    """
    if _can is None:
        raise PolicyNotRegistered("no authorization policy registered")
    return _can(actor, action, obj, league)


def scopes_for(actor: Actor, action: str) -> Scopes:
    """The league and team ids in which ``actor`` holds ``action``."""
    if _scopes_for is None:
        raise PolicyNotRegistered("no authorization policy registered")
    return _scopes_for(actor, action)


def mode_for(
    actor: Actor, action: str, obj: Any = None, league: Optional[Any] = None
) -> str:
    """The rollout mode that decides ``action`` on ``obj``: ``off``, ``shadow`` or ``on``.

    Exactly the lookup ``decide()`` uses, for code that must know the mode
    without deciding (R3-7, R3-9): with an object, the object's own leagues;
    without one, the given ``league`` (pass the request's active league, as
    the adapters do). *Off* without a registered lookup, and *off* (logged)
    when the lookup fails. No query beyond the cached rollout rows.
    """
    try:
        return _rollout(actor, action, obj, league) if _rollout is not None else OFF
    except Exception:
        logger.exception("authz rollout lookup failed action=%s", action)
        return OFF


def shadow_compare(
    actor: Actor, action: str, obj: Any, league: Optional[Any], legacy: bool, new: bool
) -> None:
    """Hand one compared decision to the shadow comparator (R2-5, R43).

    What ``decide()`` does in *shadow* after asking the kernel, for code that
    compares a whole page or lookup itself (R3-7, R3-9): the registered
    recorder gets every decision, agreements included; a failing recorder is
    logged and never breaks the request. Without a recorder a disagreement is
    logged here.
    """
    if _shadow is not None:
        try:
            _shadow(actor, action, obj, league, legacy, new)
        except Exception:  # the comparator must never break the request either
            logger.exception("authz shadow recorder failed action=%s", action)
    elif new != legacy:
        logger.warning(
            "authz disagreement action=%s legacy=%s new=%s kind=%s user=%s official=%s obj=%s",
            action,
            legacy,
            new,
            "widening" if new else "narrowing",
            actor.user_id,
            actor.official_id,
            f"{type(obj).__name__}:{getattr(obj, 'pk', None)}",
        )


def decide(
    actor: Actor,
    action: str,
    obj: Any = None,
    league: Optional[Any] = None,
    *,
    legacy: Callable[[], bool],
) -> bool:
    """The one helper every authorization choke point calls (R68, D33).

    Takes ``can()``'s arguments, plus ``legacy``: a thunk (keyword-only) evaluated
    only in *off* and *shadow*. The league and area's rollout mode decides: *off*
    returns the legacy result; *shadow* returns the legacy result and logs a
    disagreement with ``can()``; *on* returns ``can()`` and never calls ``legacy``.
    Without a registered rollout lookup (or a row) the mode is *off*: today's
    behaviour. A failing lookup is *off* too, and logged: *off* is defined as
    today's behaviour, so the switch itself never breaks a request.
    """
    mode = mode_for(actor, action, obj, league)
    if mode == ON:
        return can(actor, action, obj, league)
    result = bool(legacy())
    if mode == SHADOW:
        try:
            new = can(actor, action, obj, league)
        except Exception:  # shadow must never break the request: legacy decides
            logger.exception("authz shadow check failed action=%s", action)
            return result
        shadow_compare(actor, action, obj, league, result, bool(new))
    return result

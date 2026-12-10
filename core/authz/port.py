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

    ``platform`` means everywhere (a ``sys`` grant); otherwise the league and
    team ids in which the action is held. ``visible_to`` querysets filter on it.
    """

    platform: bool = False
    league_ids: FrozenSet[int] = frozenset()
    team_ids: FrozenSet[int] = frozenset()


NO_SCOPES = Scopes()

OFF, SHADOW, ON = "off", "shadow", "on"
MODES = (OFF, SHADOW, ON)

logger = logging.getLogger("authz.shadow")

CanFn = Callable[[Actor, str, Any, Optional[Any]], bool]
ScopesFn = Callable[[Actor, str], Scopes]

RolloutFn = Callable[[Actor, str, Any, Optional[Any]], str]
# (actor, action, obj, league, legacy result, kernel result) -> None
ShadowFn = Callable[[Actor, str, Any, Optional[Any], bool, bool], None]

_can: Optional[CanFn] = None
_scopes_for: Optional[ScopesFn] = None
_rollout: Optional[RolloutFn] = None
_shadow: Optional[ShadowFn] = None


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


def unregister_policy() -> None:
    """Remove the policy and the rollout lookup (tests); the comparator stays."""
    global _can, _scopes_for, _rollout
    _can = _scopes_for = _rollout = None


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
    try:
        mode = _rollout(actor, action, obj, league) if _rollout is not None else OFF
    except Exception:
        logger.exception("authz rollout lookup failed action=%s", action)
        mode = OFF
    if mode == ON:
        return can(actor, action, obj, league)
    result = bool(legacy())
    if mode == SHADOW:
        try:
            new = can(actor, action, obj, league)
        except Exception:  # shadow must never break the request: legacy decides
            logger.exception("authz shadow check failed action=%s", action)
            return result
        if _shadow is not None:
            try:
                _shadow(actor, action, obj, league, result, bool(new))
            except Exception:  # the comparator must never break the request either
                logger.exception("authz shadow recorder failed action=%s", action)
        elif new != result:
            logger.warning(
                "authz disagreement action=%s legacy=%s new=%s kind=%s user=%s official=%s obj=%s",
                action,
                result,
                new,
                "widening" if new else "narrowing",
                actor.user_id,
                actor.official_id,
                f"{type(obj).__name__}:{getattr(obj, 'pk', None)}",
            )
    return result

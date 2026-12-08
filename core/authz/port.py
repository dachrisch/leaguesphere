"""The authorization port: lower layers ask ``can()`` without importing ``access``.

``access`` registers its policy in ``AccessConfig.ready()``. ``gamedays``,
``officials`` and ``passcheck`` import only this module.
"""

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

CanFn = Callable[[Actor, str, Any, Optional[Any]], bool]
ScopesFn = Callable[[Actor, str], Scopes]

_can: Optional[CanFn] = None
_scopes_for: Optional[ScopesFn] = None


def register_policy(can: CanFn, scopes_for: ScopesFn) -> None:
    """Install the policy. The last registration wins (``ready()`` may rerun)."""
    global _can, _scopes_for
    _can, _scopes_for = can, scopes_for


def unregister_policy() -> None:
    """Remove the policy (tests)."""
    global _can, _scopes_for
    _can = _scopes_for = None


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

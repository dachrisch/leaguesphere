"""What the DRF, view and template adapters share (R1-5): one decision per object.

``check()`` asks ``can()`` (or ``decide()``, when the call site hands over its
legacy check) **once per action, object and league** in a request: a template
that tests the same gameday in three places, or a view that checks the same
object twice, costs one decision. The memo lives on the request's actor, so it
dies with the request; the shared ``ANONYMOUS`` actor keeps nothing (its cache
drops every write) and simply decides again.
"""

from typing import Any, Callable, Hashable, Optional

from core.authz.actor import Actor
from core.authz.port import can, decide

Legacy = Optional[Callable[[], bool]]


def _pk(value: Any) -> Any:
    return getattr(value, "pk", value)


def _memo_key(action: str, obj: Any, league: Any) -> Optional[Hashable]:
    """``None`` when ``obj`` cannot be told apart from another one (no pk)."""
    if obj is None:
        return action, None, _pk(league)
    pk = getattr(obj, "pk", None)
    if pk is None:
        return None
    kind = type(obj)
    return action, (kind.__module__, kind.__qualname__, pk), _pk(league)


def check(
    actor: Actor,
    action: str,
    obj: Any = None,
    league: Any = None,
    legacy: Legacy = None,
) -> bool:
    """May ``actor`` do ``action`` on ``obj``? Decided once per request.

    Without ``legacy`` the kernel decides (``can()``); with it the rollout
    switch does (``decide()``: *off* and *shadow* return ``legacy()``). The first
    decision for an action and object is reused by later calls of the same kind
    (kernel-only, or routed through the switch); the two kinds are memoised
    apart, because they answer differently while the area is *off*.
    """
    key = _memo_key(action, obj, league)
    if key is not None:
        # a kernel answer and a switch-routed answer differ while the area is
        # off: never hand one out for the other
        key = key + (legacy is None,)
    memo = actor.cache.get("decisions")
    if memo is None:
        memo = {}
        actor.cache["decisions"] = memo
    if key in memo:
        return memo[key]
    if legacy is None:
        allowed = can(actor, action, obj, league)
    else:
        allowed = decide(actor, action, obj, league, legacy=legacy)
    if key is not None:
        memo[key] = allowed
    return allowed

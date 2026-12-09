"""What the DRF, view and template adapters share (R1-5): one decision per object.

``check()`` asks ``can()`` **once per action, object and league** in a request: a template
that tests the same gameday in three places, or a view that checks the same
object twice, costs one decision. A switch-routed decision (with a legacy
check) is not memoised: its answer belongs to that legacy check. The memo
assumes an object does not change within the request: a view that changes a
state the policy reads (a gameday's status, a game's completion) and then asks
again must pass a fresh copy without a pk, or ask ``can()`` directly. The memo lives on the request's actor, so it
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
    """May ``actor`` do ``action`` on ``obj``? A kernel answer is decided once.

    Without ``legacy`` the kernel decides (``can()``), once per action, object
    and league in a request. With it the rollout switch does (``decide()``:
    *off* and *shadow* return ``legacy()``), on every call: two call sites can
    hand over different legacy checks for the same object, and reusing one's
    answer for the other would widen it (review C-18). Its inputs (grants,
    rollout rows) are cached on the actor, so a repeat costs no query.
    """
    if legacy is not None:
        return decide(actor, action, obj, league, legacy=legacy)
    key = _memo_key(action, obj, league)
    memo = actor.cache.get("decisions")
    if memo is None:
        memo = {}
        actor.cache["decisions"] = memo
    if key in memo:
        return memo[key]
    allowed = can(actor, action, obj, league)
    if key is not None:
        memo[key] = allowed
    return allowed

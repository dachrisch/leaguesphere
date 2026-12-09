"""Request context for the authorization kernel: the actor and the active league.

Backed by ``contextvars`` so it is safe under threads and ``asyncio``: a
``sync_to_async`` call copies the context, and a reused worker thread never
sees the previous request's value because ``authz_scope`` always restores it.
"""

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Iterator, Optional

from core.authz.actor import ANONYMOUS, Actor

_actor: ContextVar[Actor] = ContextVar("authz_actor", default=ANONYMOUS)
_league: ContextVar[Optional[int]] = ContextVar("authz_league", default=None)


def current_actor() -> Actor:
    """The actor of the current request; anonymous outside any scope."""
    return _actor.get()


def active_league() -> Optional[int]:
    """The active league id, or ``None`` when the request names none."""
    return _league.get()


@contextmanager
def authz_scope(actor: Actor, league: Optional[int] = None) -> Iterator[None]:
    """Set actor and active league for the block; restore the previous values.

    Nesting restores the outer values, also when the block raises.
    """
    actor_token = _actor.set(actor)
    league_token = _league.set(league)
    try:
        yield
    finally:
        _league.reset(league_token)
        _actor.reset(actor_token)

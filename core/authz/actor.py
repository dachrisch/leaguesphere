"""The actor the authorization kernel decides for (D16).

An actor is a Django user, a Moodle-session official, or both. A referee who
signs in through Moodle has no ``request.user`` (``officials/identity.py``), so
the kernel takes ``Actor(user, official_id)`` instead of a user. This module
imports no models: it sits in ``core`` and is used by every app.
"""

from dataclasses import dataclass, field
from typing import Any, Optional


class _NoCache(dict):
    """A cache that keeps nothing: for the shared ``ANONYMOUS`` instance.

    ``ANONYMOUS`` is one module-level object (and the context default), so a
    real cache on it would live for the whole process and leak between
    requests. Every request that needs a cache builds its own ``Actor``.

    Reads always miss, so a cache site must return the value it just computed,
    never read it back after writing it::

        held = actor.cache.get(key)
        if held is None:
            held = compute()
            actor.cache[key] = held
        return held
    """

    def __setitem__(self, key, value):
        pass


@dataclass(frozen=True)
class Actor:
    """Who is acting.

    ``user`` is a Django user (or ``AnonymousUser``/``None``); ``official_id``
    is the Moodle-session official's id, or ``None``.
    """

    user: Any = None
    official_id: Optional[int] = None
    # Per-request scratch space for the policy (e.g. the loaded grants), so a
    # request that asks ``can()`` many times loads them once. Not part of the
    # actor's identity.
    cache: dict = field(default_factory=dict, compare=False, repr=False, hash=False)

    @property
    def user_id(self) -> Optional[int]:
        if not self.is_user:
            return None
        return getattr(self.user, "pk", None)

    @property
    def is_user(self) -> bool:
        """True for a signed-in Django user."""
        return bool(getattr(self.user, "is_authenticated", False))

    @property
    def is_anonymous(self) -> bool:
        """True when neither a signed-in user nor an acting official exists."""
        return not self.is_user and self.official_id is None


ANONYMOUS = Actor(cache=_NoCache())

"""Who recorded a scoring row: a Django user or a Moodle-only referee (R3-4).

``TeamLog.author`` and ``GameEvent.author`` are ``User`` foreign keys, so they
cannot hold a referee who signed in through Moodle and has no Django account
(D16). Such a referee's rows store ``author=None`` and ``official=<id>``.

The writers already take an ``author`` and hand it on unchanged (the score
edit, the undo, the result correction), so the referee travels in that same
argument as an ``ActingOfficial``. Only the code that stores a row looks
inside it, through ``author_and_official``. A signed-in user is passed as the
``User`` it always was and stores ``author=user`` exactly as before.
"""

from dataclasses import dataclass
from typing import Any, Optional, Tuple


@dataclass(frozen=True)
class ActingOfficial:
    """A referee with no Django user who records a row (D16)."""

    official_id: int
    # Read like a user by code that only needs an id or a login state:
    # ``getattr(author, "pk", None)`` is ``None`` and the referee is no user.
    pk = None
    is_authenticated = False

    def get_username(self) -> str:
        return ""


def author_and_official(recorder: Any) -> Tuple[Any, Optional[int]]:
    """``(author, official_id)`` to store for a writer's ``author`` argument."""
    if isinstance(recorder, ActingOfficial):
        return None, recorder.official_id
    return recorder, None


def official_id_of(recorder: Any) -> Optional[int]:
    """The acting official's id, or ``None`` for a user (or no recorder)."""
    return author_and_official(recorder)[1]

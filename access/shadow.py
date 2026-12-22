"""The shadow comparator (R2-5, R43): what *shadow* records, and how.

In *shadow* the legacy check decides and ``decide()`` asks the kernel next to
it, then hands both answers here. Nothing is written to the database in the
request: the comparator writes log lines to the ``authz.shadow`` logger, which
leave the server for Loki, so they carry **ids only** (user id, official id,
object type and pk, league id), never names.

- One WARNING line per disagreement: ``kind`` (``widening`` = the kernel
  allows what legacy refuses, ``narrowing`` = the reverse) and ``intended``,
  the reviewed reason a widening is wanted (see ``INTENDED``) or ``-``.
- One INFO line per request and (league, area) with the number of compared
  decisions, agreements included, for visibility per league; and one per area
  with ``league=*``, where every decision counts once however many leagues it
  touches: the R43 floor counts these. Agreements are counted, never recorded
  one by one.

``report_authz_disagreements`` reads these lines back. Query budget: the
kernel's inputs (grants, predicates) are cached on the actor, and the widening
classification reuses them. Naming the leagues a decision counts in can cost
one cached query of its own (a team's current leagues) where ``can()`` did not
need them: constant per request, never one per item.
"""

import logging
import threading
from collections import Counter
from typing import Any, FrozenSet, Optional, Tuple

from django.core.signals import request_finished

from access import actions as catalogue
from access import policy, predicates
from core.authz import Actor, register_shadow

logger = logging.getLogger("authz.shadow")

WIDENING, NARROWING = "widening", "narrowing"
DISAGREEMENT = "authz shadow disagreement"
DECISIONS = "authz shadow decisions"
ALL_LEAGUES = "*"  # the per-area total line: what the R43 floor counts
NONE = "-"

# The kernel rule that allowed a widening -> the decision that makes it
# intended (plan R2-5: the D7 seed grants these on purpose, legacy refuses
# them). Anything else is an unintended widening and fails the R43 gate.
INTENDED = {
    "referee": "D30",  # an official signed up for the gameday scores it
    "author": "D36",  # the author edits their own gameday
    "team:passcheck": "D35",  # the officiating team runs the pass check
    "team:TEAM_MANAGER": "UP-TM",  # personal TMs (UserPermissions "Teammanager")
    "team:SCOREKEEPER": "UP-TM",
    "team:TEAM_ACCOUNT": "D42",  # seeded shared team accounts (no people.manage)
    "league:LEAGUE_ADMIN": "D7-author",  # gameday authors seeded as league admins
    "sys:OFFICIALS_COORDINATOR": "D38",  # offd and the association accounts
    "club:CLUB_MANAGER": "#3242",  # club managers read their own club's referee names
}


def matched_rule(actor: Actor, action: str, obj: Any = None, league: Any = None):
    """The first kernel rule that allows ``action``, or ``None``.

    Follows ``policy.can()`` step by step (a test holds the two together):
    ``public``, a grant as ``<scope>:<preset or action>``, ``referee`` or
    ``author``. Asked only for a widening, after ``can()`` has cached every
    input it reads.
    """
    if catalogue.ACTIONS[action].public_read:
        if policy.PUBLIC_READS[action](obj):
            return "public"
        action = "gameday.read_draft"
    if actor.is_anonymous:
        return None
    locked = action == "game.score" and predicates.is_completed(obj)
    for held in policy.grants_for(actor):
        if locked and held.preset not in policy.COMPLETED_GAME_SCORERS:
            continue
        if action in held.actions and policy._matches(actor, action, held, obj, league):
            return _grant_rule(held, action)
    if locked:
        return None
    if action in policy.REFEREE_ACTIONS and predicates.is_signed_up_official(
        actor, obj
    ):
        return "referee"
    if action in policy.AUTHOR_ACTIONS and predicates.is_author(actor, obj):
        return "author"
    return None


def _grant_rule(held: policy.Held, action: str) -> str:
    scope = {catalogue.PLATFORM: "sys"}.get(held.scope, held.scope)
    if held.scope == catalogue.TEAM and action.startswith("passcheck."):
        return "team:passcheck"
    return f"{scope}:{held.preset or action}"


def intended(rule: Optional[str]) -> str:
    """The decision that makes a widening by ``rule`` intended, or ``-``."""
    return INTENDED.get(rule, NONE)


def league_keys(actor: Actor, action: str, obj: Any, league: Any) -> Tuple[str, ...]:
    """Where a decision counts: ``sys`` for a platform area, else its leagues."""
    if catalogue.ACTION_AREA[action] in catalogue.PLATFORM_AREAS:
        return ("sys",)
    leagues: FrozenSet[int] = predicates.league_ids_of(actor, obj, league)
    return tuple(str(pk) for pk in sorted(leagues)) or (NONE,)


def object_ref(obj: Any) -> str:
    """``Type:pk``: ids only, never ``str(obj)``."""
    if obj is None:
        return NONE
    # ``__class__``, not ``type()``: a lazily loaded object names its model
    return f"{obj.__class__.__name__}:{getattr(obj, 'pk', None)}"


# --- per-request counts ------------------------------------------------------

_local = threading.local()


def _counts() -> Counter:
    counts = getattr(_local, "counts", None)
    if counts is None:
        counts = _local.counts = Counter()
    return counts


def record(
    actor: Actor, action: str, obj: Any, league: Any, legacy: bool, new: bool
) -> None:
    """``decide()``'s shadow recorder: count the decision, log a disagreement."""
    area = catalogue.ACTION_AREA[action]
    leagues = league_keys(actor, action, obj, league)
    counts = _counts()
    counts[(ALL_LEAGUES, area)] += 1
    for key in leagues:
        counts[(key, area)] += 1
    if new == legacy:
        return
    kind = WIDENING if new else NARROWING
    rule = matched_rule(actor, action, obj, league) if new else None
    logger.warning(
        DISAGREEMENT + " kind=%s intended=%s rule=%s league=%s area=%s action=%s"
        " legacy=%s new=%s user=%s official=%s obj=%s",
        kind,
        intended(rule) if new else NONE,
        rule or NONE,
        ",".join(leagues),
        area,
        action,
        legacy,
        new,
        actor.user_id if actor.user_id is not None else NONE,
        actor.official_id if actor.official_id is not None else NONE,
        object_ref(obj),
    )


def flush(**kwargs) -> None:
    """Log the counted decisions, one line per (league, area), and reset.

    Connected to ``request_finished``; a management command calls it itself.
    """
    counts = _counts()
    for (key, area), n in sorted(counts.items(), key=_line_order):
        logger.info(DECISIONS + " league=%s area=%s n=%d", key, area, n)
    counts.clear()


def _line_order(item):
    """``*`` first, then ``sys``, then league pks by number, then ``-``."""
    (key, area), _ = item
    if key == ALL_LEAGUES:
        rank = (0, 0)
    elif key == "sys":
        rank = (1, 0)
    elif key.isdigit():
        rank = (2, int(key))
    else:
        rank = (3, 0)
    return (area, rank)


def install() -> None:
    """Register the comparator with ``core.authz`` (``AccessConfig.ready()``)."""
    register_shadow(record)
    request_finished.connect(flush, dispatch_uid="access.shadow.flush")

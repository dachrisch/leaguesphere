"""The write audit (D5, R48): what a ``SYSTEM_ADMIN`` writes in a league.

``core.authz.audit_write`` hands every allowed write here. A row is written
only when the action's area is *on* for the object's league and the actor holds
a platform ``SYSTEM_ADMIN`` grant: that is when the kernel, not the legacy
rule, let a system admin into the league. With every area *off* nothing is
written, so the old behaviour is unchanged.

Query budget: the rollout rows and the grants are the ones ``decide()`` already
cached on the actor, so a write that is not audited costs no query; an audited
one costs its insert.
"""

from typing import Any

from django.db import IntegrityError, transaction

from access import actions as catalogue
from access import policy, predicates
from access.models import AuditEvent, DenialAudit
from access.service.rollout import live_areas, modes_for, rollout_mode_for
from core.authz import ON, Actor, register_write_audit
from core.authz.views import refusal_scope, register_denial_audit

SYSTEM_ADMIN = "SYSTEM_ADMIN"


def is_system_admin(actor: Actor) -> bool:
    """The actor holds the platform ``SYSTEM_ADMIN`` preset."""
    return any(
        held.preset == SYSTEM_ADMIN and held.scope == catalogue.PLATFORM
        for held in policy.grants_for(actor)
    )


def object_ref(obj: Any) -> str:
    """``Type:pk``: ids only, never ``str(obj)``."""
    if obj is None:
        return "-"
    return f"{obj.__class__.__name__}:{getattr(obj, 'pk', None)}"


def applies(actor: Actor, action: str, obj: Any = None, league: Any = None) -> bool:
    """Before the write: may it be recorded? No query while its area is *off*.

    With an object, its league's mode decides (the cached rollout rows);
    without one (a write that creates it) any league in *on* may be its. Only
    then are the actor's grants asked, which ``decide()`` has mostly cached.
    """
    area = catalogue.ACTION_AREA[action]
    if actor.is_anonymous or area is None:
        return False
    if area not in live_areas(actor):
        return False
    if obj is None and league is None:
        if ON not in (mode for (_, a), mode in modes_for(actor).items() if a == area):
            return False
    elif rollout_mode_for(actor, action, obj, league) != ON:
        return False
    return is_system_admin(actor)


def record_write(actor: Actor, action: str, obj: Any = None, league: Any = None):
    """Write an ``AuditEvent`` per league for a system admin's write in *on*."""
    if actor.is_anonymous or catalogue.ACTION_AREA[action] is None:
        return
    if rollout_mode_for(actor, action, obj, league) != ON:
        return
    if not is_system_admin(actor):
        return
    leagues = sorted(predicates.league_ids_of(actor, obj, league))
    AuditEvent.objects.bulk_create(
        AuditEvent(
            actor_id=actor.user_id,
            actor_label=f"user:{actor.user_id}",
            action=action,
            scope_key=f"league:{league_id}",
            object_ref=object_ref(obj),
        )
        for league_id in leagues
    )


def record_denial(actor: Actor, action: str, obj: Any, league: Any, route: str) -> None:
    """A refusal the kernel decided (R4-5; R47, D24): its area is *on* for the
    object (or the given league); a legacy refusal is not audited. The rollout
    rows are cached on the actor."""
    if rollout_mode_for(actor, action, obj, league) != ON:
        return
    _sampled(actor, action, refusal_scope(obj, league) or "sys", route)


def record_forbidden(actor: Actor, action: str, scope_key: str, route: str) -> None:
    """A 403 response no choke point noted (a view that raised it itself),
    recorded by ``access.middleware``: only once some area is in *shadow* or
    *on* (with every area *off* nothing is written), sampled like the rest."""
    if not live_areas(actor):  # cached rows: no query
        return
    _sampled(actor, action, scope_key, route)


def _sampled(actor: Actor, action: str, scope_key: str, route: str) -> None:
    """At most one row per actor and route in each 10-minute window: one
    insert, which the unique constraint refuses for a repeat (also for two
    concurrent refusals). Its own savepoint keeps a refusal from breaking an
    outer transaction."""
    if actor.user_id is not None:
        label = f"user:{actor.user_id}"
    else:
        label = f"official:{actor.official_id}"
    try:
        with transaction.atomic():
            DenialAudit.objects.create(
                actor_id=actor.user_id,
                actor_label=label,
                action=action[:64],
                scope_key=scope_key[:32],
                route=(route or "")[:200],
            )
    except IntegrityError:
        pass  # sampled: this window already has its row


def install() -> None:
    register_write_audit(record_write, applies)
    register_denial_audit(record_denial)

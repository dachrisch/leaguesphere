"""Authorization port and request context (R1-1). See ``core.authz.port``."""

from core.authz.actor import ANONYMOUS, Actor
from core.authz.context import active_league, authz_scope, current_actor
from core.authz.errors import REFUSED_DETAIL, PolicyNotRegistered
from core.authz.port import (
    MODES,
    NO_SCOPES,
    OFF,
    ON,
    SHADOW,
    Scopes,
    audit_write,
    can,
    decide,
    policy_registered,
    register_policy,
    register_rollout,
    register_shadow,
    register_write_audit,
    scopes_for,
    unregister_policy,
    unregister_shadow,
    write_audit_applies,
)

__all__ = [
    "MODES",
    "OFF",
    "ON",
    "SHADOW",
    "audit_write",
    "decide",
    "register_rollout",
    "register_shadow",
    "register_write_audit",
    "ANONYMOUS",
    "Actor",
    "NO_SCOPES",
    "PolicyNotRegistered",
    "REFUSED_DETAIL",
    "Scopes",
    "active_league",
    "authz_scope",
    "can",
    "current_actor",
    "policy_registered",
    "register_policy",
    "scopes_for",
    "unregister_policy",
    "unregister_shadow",
    "write_audit_applies",
]

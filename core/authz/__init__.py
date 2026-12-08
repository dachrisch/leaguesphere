"""Authorization port and request context (R1-1). See ``core.authz.port``."""

from core.authz.actor import ANONYMOUS, Actor
from core.authz.context import active_league, authz_scope, current_actor
from core.authz.errors import REFUSED_DETAIL, PolicyNotRegistered
from core.authz.port import (
    NO_SCOPES,
    Scopes,
    can,
    policy_registered,
    register_policy,
    scopes_for,
    unregister_policy,
)

__all__ = [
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
]

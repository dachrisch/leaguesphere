"""Best-effort analytics capture for Flag & Fun registration writes (#3134)."""

import logging

from gamedays.models import FlagFunEvent

logger = logging.getLogger("gamedays.service.flagfun_events")

ACTION_CREATED = FlagFunEvent.ACTION_CREATED
ACTION_EDITED = FlagFunEvent.ACTION_EDITED
ACTION_WITHDRAWN = FlagFunEvent.ACTION_WITHDRAWN
ALLOWED_ACTIONS = frozenset({ACTION_CREATED, ACTION_EDITED, ACTION_WITHDRAWN})

OUTCOME_SUCCESS = FlagFunEvent.OUTCOME_SUCCESS
OUTCOME_BLOCKED = FlagFunEvent.OUTCOME_BLOCKED

REASON_NOT_ALLOWED = "not_allowed"
REASON_INVALID_INPUT = "invalid_input"
REASON_ASSOCIATION_MISMATCH = "association_mismatch"
REASON_ALREADY_WITHDRAWN = "already_withdrawn"
ALLOWED_REASONS = frozenset(
    {
        REASON_NOT_ALLOWED,
        REASON_INVALID_INPUT,
        REASON_ASSOCIATION_MISMATCH,
        REASON_ALREADY_WITHDRAWN,
    }
)

ROLE_TEAM = "team"
ROLE_ASSOCIATION = "association"
ROLE_ADMIN = "admin"
ALLOWED_ROLES = frozenset({ROLE_TEAM, ROLE_ASSOCIATION, ROLE_ADMIN})

NAME_KIND_NEW = "new"
NAME_KIND_EXACT = "exact_existing"
NAME_KIND_VARIANT = "variant_existing"
ALLOWED_NAME_KINDS = frozenset({NAME_KIND_NEW, NAME_KIND_EXACT, NAME_KIND_VARIANT})

CHANGED_FIELDS = frozenset(
    {
        "tournament_name",
        "date_from",
        "date_to",
        "comment",
        "is_international",
        "additional_teams",
        "additional_referees",
    }
)

MAX_COUNT = 1000
MAX_ID = 10**12
MAX_LEAD_DAYS = 36500

_INT_RANGES = {
    "association_id": (1, MAX_ID),
    "team_id": (1, MAX_ID),
    "additional_teams_total": (0, MAX_COUNT),
    "additional_teams_known": (0, MAX_COUNT),
    "additional_teams_free_text": (0, MAX_COUNT),
    "additional_referees_total": (0, MAX_COUNT),
    "additional_referees_known": (0, MAX_COUNT),
    "additional_referees_free_text": (0, MAX_COUNT),
    "lead_days": (-MAX_LEAD_DAYS, MAX_LEAD_DAYS),
}
_BOOL_KEYS = frozenset({"is_international"})
_ENUM_KEYS = {
    "name_kind": ALLOWED_NAME_KINDS,
    "actor_role": ALLOWED_ROLES,
}


def sanitize_metadata(metadata):
    """Keep only whitelisted numeric, boolean and enum values.

    Names, comments, tokens and arbitrary strings never pass this filter.
    """
    if not isinstance(metadata, dict):
        return {}
    cleaned = {}
    for key, value in metadata.items():
        if key in _INT_RANGES:
            low, high = _INT_RANGES[key]
            if type(value) is int and low <= value <= high:
                cleaned[key] = value
        elif key in _BOOL_KEYS:
            if type(value) is bool:
                cleaned[key] = value
        elif key in _ENUM_KEYS:
            if isinstance(value, str) and value in _ENUM_KEYS[key]:
                cleaned[key] = value
        elif key == "changed_fields":
            if isinstance(value, (list, tuple)) and all(
                isinstance(item, str) and item in CHANGED_FIELDS for item in value
            ):
                cleaned[key] = sorted(set(value))
    return cleaned


def record_event(
    *,
    actor_user=None,
    action,
    outcome=OUTCOME_SUCCESS,
    reason="",
    metadata=None,
):
    """Insert one analytics row; failures must never break the user's action."""
    try:
        if reason not in ALLOWED_REASONS:
            reason = ""
        return FlagFunEvent.objects.create(
            actor_user=actor_user,
            action=action,
            outcome=outcome,
            reason=reason,
            metadata=sanitize_metadata(metadata),
        )
    except Exception as error:
        logger.warning(
            "Could not record Flag & Fun event (%s/%s): %s",
            action,
            outcome,
            type(error).__name__,
        )
        return None


def build_metadata(registration, *, actor_role, name_kind):
    """Privacy-safe metadata for a persisted registration.

    Counts known and free-text additional rows; no team names, referee names,
    tournament names or comments are included.
    """
    teams = list(registration.additional_teams.all())
    referees = list(registration.additional_referees.all())
    teams_known = sum(1 for row in teams if row.team_id is not None)
    referees_known = sum(1 for row in referees if row.official_id is not None)
    return {
        "association_id": registration.association_id,
        "team_id": registration.team_id,
        "is_international": bool(registration.is_international),
        "additional_teams_total": len(teams),
        "additional_teams_known": teams_known,
        "additional_teams_free_text": len(teams) - teams_known,
        "additional_referees_total": len(referees),
        "additional_referees_known": referees_known,
        "additional_referees_free_text": len(referees) - referees_known,
        "lead_days": (registration.date_from - registration.created_at.date()).days,
        "name_kind": name_kind,
        "actor_role": actor_role,
    }

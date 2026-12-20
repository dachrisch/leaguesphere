"""Best-effort analytics capture for officials self-service writes."""

import logging

from gamedays.models import Gameinfo
from officials.models import OfficialSelfServiceEvent
from officials.selfservice.policy import is_officials_staff

logger = logging.getLogger("officials.selfservice.events")

ROLE_SELF = OfficialSelfServiceEvent.Role.SELF
ROLE_ON_BEHALF = OfficialSelfServiceEvent.Role.ON_BEHALF

ACTION_LOGIN = OfficialSelfServiceEvent.Action.LOGIN
ACTION_CLAIM = OfficialSelfServiceEvent.Action.CLAIM
ACTION_ADD_ASSIGNMENT = OfficialSelfServiceEvent.Action.ADD_ASSIGNMENT
ACTION_UNASSIGN = OfficialSelfServiceEvent.Action.UNASSIGN
ACTION_DFFL_CLEAR = OfficialSelfServiceEvent.Action.DFFL_CLEAR
ACTION_EXTERNAL_ADD = OfficialSelfServiceEvent.Action.EXTERNAL_ADD
ACTION_EXTERNAL_EDIT = OfficialSelfServiceEvent.Action.EXTERNAL_EDIT
ACTION_EXTERNAL_DELETE = OfficialSelfServiceEvent.Action.EXTERNAL_DELETE

OUTCOME_SUCCESS = OfficialSelfServiceEvent.Outcome.SUCCESS
OUTCOME_BLOCKED = OfficialSelfServiceEvent.Outcome.BLOCKED

REASON_NAME_MISMATCH = "name_mismatch"
REASON_ROW_CHANGED = "row_changed"
REASON_ALREADY_ASSIGNED = "already_assigned"
REASON_POSITION_TAKEN = "position_taken"
REASON_FUTURE_GAMEDAY = "future_gameday"
REASON_INVALID_CREDENTIALS = "invalid_credentials"
REASON_NO_OFFICIAL = "no_official"
REASON_MOODLE_UNAVAILABLE = "moodle_unavailable"

ALLOWED_REASONS = frozenset(
    {
        REASON_NAME_MISMATCH,
        REASON_ROW_CHANGED,
        REASON_ALREADY_ASSIGNED,
        REASON_POSITION_TAKEN,
        REASON_FUTURE_GAMEDAY,
        REASON_INVALID_CREDENTIALS,
        REASON_NO_OFFICIAL,
        REASON_MOODLE_UNAVAILABLE,
    }
)

ROW_KINDS = frozenset({"unassigned", "mapped"})
MAX_ROWS = 1000


def _official_id(official):
    if official is None:
        return None
    if isinstance(official, int):
        return official
    return getattr(official, "pk", None)


def _clean_metadata(metadata):
    if not isinstance(metadata, dict):
        return {}
    cleaned = {}
    row_kind = metadata.get("row_kind")
    if row_kind in ROW_KINDS:
        cleaned["row_kind"] = row_kind
    rows = metadata.get("rows")
    if type(rows) is int and 1 <= rows <= MAX_ROWS:
        cleaned["rows"] = rows
    return cleaned


def record_event(
    *,
    official=None,
    actor_user=None,
    role,
    action,
    outcome,
    reason="",
    season_id=None,
    league_id=None,
    metadata=None,
):
    """Insert one analytics row; failures must never break the user's action."""
    try:
        if reason not in ALLOWED_REASONS:
            reason = ""
        return OfficialSelfServiceEvent.objects.create(
            official_id=_official_id(official),
            actor_user=actor_user,
            role=role,
            action=action,
            outcome=outcome,
            reason=reason,
            season_id=season_id,
            league_id=league_id,
            metadata=_clean_metadata(metadata),
        )
    except (
        Exception
    ) as error:  # pragma: no cover -- best-effort insert failure is logged, not raised
        logger.warning(
            "Could not record officials self-service event (%s/%s): %s",
            action,
            outcome,
            type(error).__name__,
        )
        return None


def resolve_role(request) -> str:
    if is_officials_staff(request):
        return ROLE_ON_BEHALF
    return ROLE_SELF


def record_request_event(
    request,
    *,
    official=None,
    action,
    outcome,
    reason="",
    season_id=None,
    league_id=None,
    metadata=None,
):
    user = getattr(request, "user", None)
    actor_user = user if getattr(user, "is_authenticated", False) else None
    role = resolve_role(request)
    return record_event(
        official=official,
        actor_user=actor_user,
        role=role,
        action=action,
        outcome=outcome,
        reason=reason,
        season_id=season_id,
        league_id=league_id,
        metadata=metadata,
    )


def row_game_scope(row):
    """(season_id, league_id) for a GameOfficial row in one query."""
    scope = (
        Gameinfo.objects.filter(pk=row.gameinfo_id)
        .values_list("gameday__season_id", "gameday__league_id")
        .first()
    )
    return scope if scope else (None, None)

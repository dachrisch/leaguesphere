"""Write referee team assignments back to Moodle (#3242).

Off by default (``MOODLE_TEAM_WRITEBACK_ENABLED``): the rollout must opt in
where a write-capable Moodle token is intended. Only officials linked to
Moodle (``Official.external_id``) are written; the result tells the caller
whether the local change is synced, local-only (unlinked) or failed.
"""

import logging
from dataclasses import dataclass

from django.conf import settings

from officials.service.moodle.moodle_api import MoodleApi, MoodleApiException

logger = logging.getLogger(__name__)

SYNCED = "synced"
FAILED = "failed"
UNLINKED = "unlinked"
DISABLED = "disabled"
NOOP = "noop"


@dataclass(frozen=True)
class MoodleTeamSyncResult:
    status: str
    error: str = ""


def writeback_enabled() -> bool:
    return bool(getattr(settings, "MOODLE_TEAM_WRITEBACK_ENABLED", False))


def _safe_error(error) -> str:
    """An error code/type only: a URL or token must never reach the UI/log."""
    message = (
        str(error) if isinstance(error, MoodleApiException) else type(error).__name__
    )
    for secret in (settings.MOODLE_WSTOKEN, settings.MOODLE_URL):
        if secret:
            message = message.replace(str(secret), "***")
    return message


def sync_team_to_moodle(official, *, api=None) -> MoodleTeamSyncResult:
    if not writeback_enabled():
        return MoodleTeamSyncResult(DISABLED)
    if not official.external_id:
        return MoodleTeamSyncResult(UNLINKED)
    api = api if api is not None else MoodleApi()
    try:
        api.update_user_team(
            str(official.external_id),
            official.team.description,
            official.team.pk,
        )
    except Exception as error:
        code = _safe_error(error)
        logger.warning(
            "Moodle team write-back failed for official=%s: %s",
            official.pk,
            code,
        )
        return MoodleTeamSyncResult(FAILED, code)
    return MoodleTeamSyncResult(SYNCED)

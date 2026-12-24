"""Resolve the logo path a fan surface may serve for a team.

Uploads live on container disk (MEDIA_ROOT), so a stale DB path can 404. The
shared rule is: the team's own logo when the file exists, otherwise the club
logo (an SG never falls back to a member club's logo), otherwise nothing.
"""

from django.core.files.storage import default_storage


def _file_exists(name) -> bool:
    if not name:
        return False
    try:
        return default_storage.exists(name)
    except OSError:
        return False


def resolve_team_logo_path(team_logo, club_logo, is_sg=False):
    """Return the stored logo path to serve, or ``None`` when none exists."""
    if _file_exists(team_logo):
        return team_logo
    if is_sg:
        return None
    if _file_exists(club_logo):
        return club_logo
    return None
